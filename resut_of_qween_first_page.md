# OCR накладной №116178 — контекст и результат

## Контекст обработки

| Параметр | Значение |
|----------|----------|
| Endpoint | `POST http://192.168.1.184:30400/v1/chat/completions` |
| Модель | `qwen-3.6` |
| Auth | Bearer master key (см. [DEV_STACK.md](DEV_STACK.md)) |
| Источник | PDF накладной заказа №116178 (4 страницы) → vision/OCR |
| Промпт | Извлеки данные из накладной следуя схеме. |
| JSON Schema | `/Users/vladimir/Downloads/shema.json` (Parsed Supply Invoice) |
| Итог прогона | `finish_reason: stop` — полный JSON в `choices[0].message.content` |

Стек и контракт API описаны в [DEV_STACK.md](DEV_STACK.md).

---

## Результат (сводка)

| Поле | Значение |
|------|----------|
| `supply_invoice_number` | `116178` |
| `supply_invoice_datetime` | `2025-03-11T00:03:46+03:00` |
| Summary qty | `285` |
| Summary sum | `4 129 800` RUB |
| Groups | **Accessory** (`product_type_id` 1011) — 24 items; **Tablet** (`product_type_id` 1004) — 41 items |
| `unrecognized_objects` | `[]` |

Полный pretty-printed JSON: [nakladnaya-116178-parsed.json](nakladnaya-116178-parsed.json)

---

## Замечания по качеству

1. **Классификация:** позиции MacBook Air (`MC6G4`, `MC6T4` и т.п.) попали в группу Tablet; по схеме для них ожидается Laptop (`1003`).
2. **Итоги:** значения `supply_invoice_summary` и `group_total_*` не сходятся с пересчётом по `items` (qty/sum по позициям отличаются от заявленных итогов).
3. **Лимит токенов:** при `max_tokens: 8192` ответ ранее обрывался (`finish_reason: length`). Для полного JSON нужен больший лимит (успешный прогон — с достаточным `max_tokens`, `finish_reason: stop`).
