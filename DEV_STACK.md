# Spark Homelab — контекст для разработки приложений

Документ фиксирует состояние стека после миграции в LAN (доступ по IP:порт, без DNS) и даёт минимальный контракт для приложений поверх LLM API.

**Хост:** `192.168.1.184` (DHCP; static IP отложен)  
**SSH:** `ssh admin@192.168.1.184`  
**IaC на сервере:** `/home/admin/flux-repo`  
**Локальная копия:** этот репозиторий (`/Users/vladimir/Downloads/flux-repo`)  
**ОС/кластер:** Ubuntu + k3s (`spark-a1fa`), деплой через `kubectl apply`

---

## 1. Архитектура

```text
Ваше приложение ──HTTP──► LiteLLM (OpenAI-compatible)
                              │
                    ┌─────────┴─────────┐
                    ▼                   ▼
                 gemma-4             qwen-3.6
              (llama.cpp+mmproj)   (llama.cpp+mmproj)
```

**Единая точка интеграции — LiteLLM**, не прямые вызовы pod’ов моделей.

Снаружи (LAN): `http://192.168.1.184:<NodePort>`  
Внутри кластера: `*.svc.cluster.local`

| Папка | Роль |
|--------|------|
| `inference/` | Gemma + Qwen (GPU, hostPath модели, vision/mmproj) |
| `access/` | LiteLLM |
| `platform/` | Open WebUI, Forgejo, Postgres, Headlamp |
| `observability/` | Grafana, Prometheus, Loki, Tempo… |
| `infrastructure/` | Traefik/cert-manager (старый DNS-путь; для LAN не обязателен) |

---

## 2. URL сервисов (LAN, HTTP)

| Сервис | URL |
|--------|-----|
| **LiteLLM API** | http://192.168.1.184:30400 |
| Open WebUI | http://192.168.1.184:30080 |
| Grafana | http://192.168.1.184:30300 |
| Headlamp | http://192.168.1.184:30466 |
| Forgejo | http://192.168.1.184:30393 |
| Forgejo SSH | `192.168.1.184:30022` |

Старые имена `*.spark.homelab.lan` в новой сети не использовать.

---

## 3. LLM API — контракт

```text
BASE_URL = http://192.168.1.184:30400/v1
API_KEY  = sk-admin-spark-001
Header:  Authorization: Bearer sk-admin-spark-001
```

### Модели

| Имя | Возможности | `max_tokens` (LiteLLM) | Контекст llama.cpp (`-c`) |
|-----|-------------|------------------------|---------------------------|
| `gemma-4` | текст + vision/OCR | **32768** | 131072 |
| `qwen-3.6` | текст + vision/OCR | **32768** | 131072 |

Конфиг: [`access/litellm-config.yaml`](access/litellm-config.yaml).

### Пример (Python)

```python
from openai import OpenAI

client = OpenAI(
    base_url="http://192.168.1.184:30400/v1",
    api_key="sk-admin-spark-001",
)

r = client.chat.completions.create(
    model="qwen-3.6",
    messages=[{"role": "user", "content": "ping"}],
    max_tokens=256,
    temperature=0,
)
print(r.choices[0].message.content)
```

### Vision / OCR

- Картинку передавать как `image_url` с `data:image/png;base64,...` (лучше PNG страниц PDF, не сырой PDF).
- `finish_reason: "length"` = упёрлись в `max_tokens` ответа, не в `-c`.
- В Postman: `"max_tokens": 32768`, timeout ≥ 5 мин, желательно `"temperature": 0`.

### Проверка

```bash
curl -sS -H "Authorization: Bearer sk-admin-spark-001" \
  http://192.168.1.184:30400/v1/models

curl -sS -H "Authorization: Bearer sk-admin-spark-001" \
  http://192.168.1.184:30400/health/readiness
```

---

## 4. Парсинг накладных (двухшаговый пайплайн)

См. подробно: [`pipeline-2step.md`](pipeline-2step.md)

```text
Картинка → ШАГ 1 (LLM OCR, плоский rows) → ШАГ 2 (код: типы/groups/суммы)
```

| Файл | Назначение |
|------|------------|
| [`pipeline-step1-prompt.txt`](pipeline-step1-prompt.txt) | промпт шага 1 |
| [`pipeline-step1-ocr.schema.json`](pipeline-step1-ocr.schema.json) | schema шага 1 |
| [`pipeline-step1-response_format.min.json`](pipeline-step1-response_format.min.json) | `response_format` для Postman |
| [`pipeline-step2-classify.py`](pipeline-step2-classify.py) | классификация без LLM |
| [`shema.improved.min.json`](shema.improved.min.json) | большая итоговая schema |

```bash
python3 pipeline-step2-classify.py step1.json > step2-result.json
```

Модель = черновик OCR; типы, дедуп и суммы лучше считать кодом.

---

## 5. Учётные записи

| Система | Доступ |
|---------|--------|
| **LiteLLM** | Master key: `sk-admin-spark-001` |
| **Forgejo** | user `spark_admin` (пароль хранить вне git; сброс через `forgejo admin user change-password` в поде) |
| **Headlamp** | SA `platform/headlamp-user`; токен: `kubectl create token headlamp-user -n platform --duration=8760h` |
| **Open WebUI** | Auth выключен |
| **Grafana** | Anonymous Admin |

---

## 6. Инфра под капотом

- **Postgres** (`platform`) — БД LiteLLM  
- **Модели:** `/home/admin/models/gemma-gguf/` (+ `mmproj-BF16.gguf`), `/home/admin/models/qwen-gguf/` (+ mmproj)  
- **Секреты в git:** SOPS + age (`*.sops.yaml`); полный `kubectl apply -k .` без age-ключа может падать на секретах  
- **Исходящий интернет** с сервера часто отсутствует → `imagePullPolicy: IfNotPresent`

---

## 7. Быстрые команды

```bash
ssh admin@192.168.1.184

kubectl get pods -n access,inference,platform,observability
kubectl get svc -A | grep NodePort

# обновить лимит ответа LiteLLM
kubectl apply -f ~/flux-repo/access/litellm-config.yaml
kubectl rollout restart deployment/litellm -n access
```

---

## 8. Техдолг / заметки

- Static IP на хосте не закреплён  
- `headlamp-user` может быть только в кластере, не в IaC  
- Ответ LLM недетерминирован (даже с тем же body); для стабильности — `temperature: 0` + постобработка  
- Не доверять `group_total_*` / summary от модели — пересчитывать у себя  

---

## 9. Чеклист перед фичей

- [ ] `curl …/v1/models` → `gemma-4`, `qwen-3.6`  
- [ ] Текстовый chat completions  
- [ ] Vision: PNG + base64  
- [ ] Для накладных — пайплайн из [`pipeline-2step.md`](pipeline-2step.md)  
- [ ] Ключ и base URL только в env, не в публичном git  
