# Спецификация: `/v1/chat/completions` (LiteLLM)

Контракт OpenAI-совместимого API через LiteLLM на `192.168.1.184:30400` — для серверной реализации клиента (текст, vision, `json_schema`).

Связанные документы: [`DEV_STACK.md`](DEV_STACK.md), [`pipeline-2step.md`](pipeline-2step.md).

## Как устроен путь запроса

```mermaid
sequenceDiagram
  participant App as YourServer
  participant LiteLLM as LiteLLM_30400
  participant Backend as Gemma_or_Qwen_llama_cpp

  App->>LiteLLM: POST /v1/chat/completions<br/>Bearer sk-admin-spark-001
  LiteLLM->>LiteLLM: route by model name
  LiteLLM->>Backend: OpenAI-compatible forward
  Backend-->>LiteLLM: completion
  LiteLLM-->>App: OpenAI-shaped JSON
```

- Снаружи: NodePort [`access/deployment.yaml`](access/deployment.yaml) → `30400` → контейнер LiteLLM `:4000`.
- Маршрутизация моделей: [`access/litellm-config.yaml`](access/litellm-config.yaml).
  - `gemma-4` → `http://gemma.inference.svc.cluster.local:8080/v1`
  - `qwen-3.6` → `http://qwen.inference.svc.cluster.local:8081/v1`
- Ваш сервер **не** ходит в pod’ы напрямую — только в LiteLLM.

---

## Базовый контракт

| Параметр | Значение |
|----------|----------|
| URL | `POST http://192.168.1.184:30400/v1/chat/completions` |
| Auth | `Authorization: Bearer sk-admin-spark-001` |
| Content-Type | `application/json` |
| Совместимость | OpenAI Chat Completions API |
| Рекомендуемый SDK | `openai` (Python/Node) с `base_url=http://192.168.1.184:30400/v1` |

Проверки живости (не completions):

- `GET /v1/models` — список `gemma-4`, `qwen-3.6`
- `GET /health/readiness`

---

## Модели

| `model` | Назначение | Лимит ответа LiteLLM | Контекст llama.cpp |
|---------|------------|----------------------|--------------------|
| `qwen-3.6` | основной для OCR/vision | `max_tokens` до **32768** | `-c 131072` |
| `gemma-4` | альтернатива vision | то же | то же |

`max_tokens` в запросе — лимит **генерации ответа**. Если `finish_reason: "length"` — ответ обрезан; увеличьте `max_tokens` (до 32768) или упростите schema/промпт.

---

## Тело запроса (минимальный текст)

```json
{
  "model": "qwen-3.6",
  "messages": [
    { "role": "user", "content": "ping" }
  ],
  "max_tokens": 256,
  "temperature": 0
}
```

Поля, которые имеет смысл всегда задавать на сервере:

- `model` — обязателен
- `messages` — массив `{role, content}`
- `temperature: 0` — для детерминизма OCR/JSON
- `max_tokens` — явно; для накладных ставить `16384`–`32768`
- `stream: false` — проще парсить на сервере (streaming опционален, OpenAI-style SSE)

---

## Multimodal (картинка + текст)

`content` у `user` — **массив частей**, не строка:

```json
{
  "model": "qwen-3.6",
  "temperature": 0,
  "max_tokens": 32768,
  "messages": [
    {
      "role": "user",
      "content": [
        { "type": "text", "text": "<промпт>" },
        {
          "type": "image_url",
          "image_url": {
            "url": "data:image/png;base64,<BASE64>"
          }
        }
      ]
    }
  ]
}
```

Практические правила для вашей реализации:

- Лучше **PNG страницы**, не сырой PDF в `data:application/pdf`.
- Base64 класть в `data:image/png;base64,...` (или `jpeg`).
- HTTP timeout клиента: **≥ 5 минут** (vision + большой JSON медленные).
- Не слать огромные PDF целиком — резать на страницы на своём сервере.

---

## Structured output (`response_format`)

LiteLLM/бэкенд принимают OpenAI-style JSON Schema:

```json
{
  "response_format": {
    "type": "json_schema",
    "json_schema": {
      "name": "invoice_ocr_flat_rows",
      "strict": false,
      "schema": { }
    }
  }
}
```

Готовый объект: [`pipeline-step1-response_format.min.json`](pipeline-step1-response_format.min.json)  
Schema шага 1: [`pipeline-step1-ocr.schema.json`](pipeline-step1-ocr.schema.json)  
Промпт: [`pipeline-step1-prompt.txt`](pipeline-step1-prompt.txt)

На сервере после ответа:

1. Взять `choices[0].message.content` (строка JSON).
2. `json.loads(...)`.
3. Проверить `finish_reason == "stop"` (не `"length"`).
4. Валидировать по своей schema.
5. Для накладных — шаг 2 локально через [`pipeline-step2-classify.py`](pipeline-step2-classify.py) (без второго LLM-вызова).

---

## Форма ответа (что парсить)

Типичный OpenAI-shape:

```json
{
  "id": "...",
  "object": "chat.completion",
  "model": "qwen-3.6",
  "choices": [
    {
      "index": 0,
      "finish_reason": "stop",
      "message": {
        "role": "assistant",
        "content": "{...json string...}"
      }
    }
  ],
  "usage": {
    "prompt_tokens": 0,
    "completion_tokens": 0,
    "total_tokens": 0
  }
}
```

Ключевые поля для сервера:

- `choices[0].message.content` — полезный результат
- `choices[0].finish_reason` — `stop` | `length` | …
- `usage` — опционально для метрик

---

## Ошибки / статусы

| Ситуация | Что делать |
|----------|------------|
| `401` | неверный/отсутствующий Bearer |
| `4xx` (bad request) | проверить `model`, формат `messages`, размер body |
| `5xx` / timeout | бэкенд занят/OOM/долгий vision — retry с backoff, увеличить timeout |
| `finish_reason: length` | увеличить `max_tokens`, уменьшить schema/страницу |
| пустой `content` | логировать полный response; не ретраить бесконечно |

Auth: master key из `general_settings.master_key` / secret LiteLLM — сейчас `sk-admin-spark-001` (в проде хранить в env/secret, не в коде).

---

## Рекомендуемая серверная обёртка

Минимальный слой на вашем бэкенде:

```text
InvoiceParseService
  1. pageImage → base64 data URL
  2. buildChatRequest(model, prompt, schema, image)
  3. POST LiteLLM /v1/chat/completions
  4. parse + validate step1 JSON
  5. classifyStep2(step1)  // локальный код
  6. return final DTO
```

Конфиг через env:

```text
LLM_BASE_URL=http://192.168.1.184:30400/v1
LLM_API_KEY=sk-admin-spark-001
LLM_MODEL=qwen-3.6
LLM_TIMEOUT_SEC=300
LLM_MAX_TOKENS=32768
```

Python-скелет:

```python
import json
import os
from openai import OpenAI

client = OpenAI(base_url=os.environ["LLM_BASE_URL"], api_key=os.environ["LLM_API_KEY"])

resp = client.chat.completions.create(
    model=os.environ.get("LLM_MODEL", "qwen-3.6"),
    temperature=0,
    max_tokens=32768,
    response_format=RESPONSE_FORMAT,  # из pipeline-step1-response_format.min.json
    messages=[{
        "role": "user",
        "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
        ],
    }],
)
if resp.choices[0].finish_reason == "length":
    raise TruncatedError()
data = json.loads(resp.choices[0].message.content)
```

---

## Что НЕ входит в endpoint

- Классификация типов (Laptop/Tablet/…) — на сервере после OCR ([`pipeline-2step.md`](pipeline-2step.md)).
- Пересчёт `group_total_*` / summary — локально, не доверять модели.
- Fine-tune / загрузка GGUF — это не API LiteLLM.
