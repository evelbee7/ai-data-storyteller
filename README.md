# AI Data Storyteller

Перетворює «сирі» таблиці (XLSX/CSV) на зв'язну історію з інсайтами.
Ключовий принцип: **усі цифри рахує детермінований код (pandas), LLM лише пише
наратив** — жодного числа у звіті, якого немає у даних.

Детальний план і обґрунтування рішень — у [PLAN.md](PLAN.md).

## Статус реалізації

| Етап | Статус |
|------|--------|
| 1. Скелет (FastAPI + React + Vite + Tailwind) | ✅ |
| 2. Парсер XLSX/CSV (кодування, типізація, чистка) | ✅ |
| 3. Facts engine (детермінований EDA) | ✅ |
| 4. LLM-контракт (Ollama, JSON, retry) | ✅ |
| 5. `/api/analyze` (конвеєр + полінг) | ⬜ |
| 6. Графіки (plotly) | ⬜ |
| 7. Фронтенд-дашборд | частково (upload + preview) |
| 8–9. Брудне тестування, деплой | ⬜ |

## Швидкий старт (розробка)

Потребує Python 3.12+ і Node 20+.

```bash
# бекенд
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r backend/requirements.txt   # Windows (Git Bash)
cd backend && ../.venv/Scripts/python -m uvicorn app.main:app --port 8000

# фронтенд (другий термінал)
cd frontend
npm install
npm run dev -- --port 5174
```

Фронтенд: http://localhost:5174 (проксі `/api` → `localhost:8000`).

Тести бекенда:

```bash
cd backend && ../.venv/Scripts/python -m pytest -q
```

## Запуск через Docker

```bash
docker compose up -d --build
# модель для LLM (першим запуском, ~5 ГБ):
docker compose exec ollama ollama pull qwen2.5:7b-instruct-q4_K_M
```

Інтерфейс: http://localhost:3000

## Вимоги до заліза (для локального LLM)

| Модель | RAM | Диск |
|--------|-----|------|
| qwen2.5:7b-instruct-q4_K_M | ~8 ГБ | ~5 ГБ |
| qwen2.5:3b-instruct-q4_K_M (fallback) | ~6 ГБ | ~2 ГБ |

Модель і URL Ollama міняються змінними `APP_OLLAMA_MODEL` / `APP_OLLAMA_URL`.

## API

| Метод | Шлях | Статус |
|-------|------|--------|
| GET | `/api/health` | робочий |
| POST | `/api/upload` — парсинг + preview + facts (статистики, кореляції, викиди, топ-групи, часові ряди) | робочий |
| POST | `/api/analyze` | етап 5 (конвеєр facts → LLM → звіт у фоновій задачі) |
| GET | `/api/status/{task_id}` | етап 5 |

Етап 4 (LLM-контракт) реалізовано і протестовано з моками; живий smoke-тест:
`PYTHONPATH=. python tests/smoke_live_llm.py sales_cp1251.csv qwen2.5:7b 420`
(потребує локального Ollama; на CPU 7B-модель відповідає 1–5 хв — це залізо, не код).

Підтримувані формати: `.csv`, `.tsv`, `.xlsx` (до 50 МБ, 500k рядків, 200 колонок).
Автодетекція кодування (cp1251/UTF-8/BOM), десяткова кома, дати «dd.mm.yyyy».

## Структура

```
backend/app/
  api/      routes.py (ендпоінти), schemas.py (Pydantic)
  core/     parser.py (етап 2), facts.py (етап 3), llm.py (етап 4),
            narrative.py (етап 4), charts.py (етап 6)
backend/tests/   pytest + 3 «брудні» fixtures (cp1251, xlsx-титульники, BOM)
frontend/src/    components/ (Uploader, DataPreview)
```
