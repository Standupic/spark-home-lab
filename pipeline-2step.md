# Двухшаговый пайплайн парсинга накладной

```text
Картинка/PDF-страница
        │
        ▼
  ШАГ 1 (LLM + vision): только OCR → плоский JSON rows
        │
        ▼
  ШАГ 2 (код): типы, groups, unrecognized, суммы
        │
        ▼
  Итоговый JSON под большую схему
```

## Шаг 1 — OCR (Postman → LiteLLM)

| Поле | Значение |
|------|----------|
| URL | `POST http://192.168.1.184:30400/v1/chat/completions` |
| model | `qwen-3.6` (или `gemma-4`) |
| max_tokens | `32768` |
| temperature | `0` |
| text | содержимое [`pipeline-step1-prompt.txt`](pipeline-step1-prompt.txt) |
| schema | [`pipeline-step1-ocr.schema.json`](pipeline-step1-ocr.schema.json) |
| image | `data:image/png;base64,...` (лучше PNG страницы, не PDF) |

`response_format`:

```json
{
  "type": "json_schema",
  "json_schema": {
    "name": "invoice_ocr_flat_rows",
    "strict": false,
    "schema": { "...вставь pipeline-step1-ocr.schema.json..." }
  }
}
```

Промпт одной строкой (для `"text"`):

```json
"Извлеки из изображения накладной ТОЛЬКО плоский список строк. Строго по JSON Schema из response_format.\n\nПРАВИЛА\n1) Ответ — только компактный JSON, без markdown и пояснений.\n2) Не классифицируй товары (не пиши product_type_id, groups, Laptop/Tablet/Smartphone).\n3) raw_name копируй ДОСЛОВНО из столбца наименования. Не заменяй iPad на iPhone и наоборот.\n4) imei — значение столбца IMEI как есть. Если пусто/пробелы — пиши \"-\".\n5) id — номер строки таблицы сверху вниз, начиная с 1.\n6) price, qty, sum — числа. Если sum не видна, посчитай price*qty.\n7) Не пропускай строки таблицы. Не дублируй строки.\n8) Не придумывай позиции, которых нет на изображении."
```

Сохрани `choices[0].message.content` в файл, например `step1.json` (pretty-print при необходимости).

## Шаг 2 — классификация (код, без LLM)

```bash
cd /Users/vladimir/Downloads/flux-repo
python3 pipeline-step2-classify.py step1.json > step2-result.json
```

Скрипт [`pipeline-step2-classify.py`](pipeline-step2-classify.py):

- пустой IMEI / `-` → `unrecognized_objects` (`missing_imei`)
- `iPhone` → Smartphone `1001`
- `iPad` / `Air … WiFi` (не Air 13/15) → Tablet `1004`
- MacBook / Air 13|15 + M-chip/RAM → Laptop `1003`
- AirPods / Pencil → Accessory `1011` (но без IMEI они уйдут в unrecognized на шаге missing_imei)
- дедуп по IMEI
- WiFi без слова iPhone → не Smartphone
- суммы `group_total_*` и `supply_invoice_summary` считает сам

Большая схема для финальной валидации: [`shema.improved.min.json`](shema.improved.min.json).

## Зачем так

| Один запрос «всё сразу» | Два шага |
|-------------------------|----------|
| OCR + типы вместе | Сначала только текст строк |
| Легко iPad → iPhone | `raw_name` фиксируется на шаге 1 |
| Кривые суммы | Суммы считает код |

## Опционально: шаг 2 через LLM

Если править эвристики в Python не хочется — второй запрос **без картинки**: в `messages` положи JSON шага 1 + большую schema + правила классификации. Но для стабильности лучше код.
