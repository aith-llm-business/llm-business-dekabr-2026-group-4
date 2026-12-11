# API-контракт

Flask, `python -m app.main` → `http://127.0.0.1:5000`. На контракт опираются `tests/test_contract.py`; изменения согласуются с командой.

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/schema` | Поля анкеты: `[{name, label, type, required}]` |
| POST | `/api/extract` | Извлечь поля из переписки |
| POST | `/api/applications` | Сохранить черновик → `201 {id, status: "draft", ...}` |
| GET | `/api/applications` | Список заявок |
| GET | `/api/applications/<id>` | Заявка; `404`, если нет |
| POST | `/api/applications/<id>/submit` | Подтверждение менеджером |

## POST /api/extract

```json
{"messages": [{"role": "client", "text": "..."}], "extractor": "baseline"}
```

Ответ `200`:

```json
{
  "fields": {"phone": {"value": "+79001234567", "source": {"message": 2, "quote": "8 (900) 123-45-67"}, "confidence": 0.6}},
  "errors": {"down_payment": "Взнос должен быть меньше стоимости автомобиля"},
  "missing": ["full_name"],
  "low_confidence": [],
  "question": "Чтобы оформить заявку, уточните, пожалуйста: ФИО.",
  "needs_human": false
}
```

`400`: пустой `messages` или неизвестный `extractor`. `501`: экстрактор не реализован.

## POST /api/applications/<id>/submit

```json
{"confirmed_by": "manager-1", "fields": {"full_name": "..."}}
```

`400` без `confirmed_by`; `422 {errors, missing}`, если анкета не готова; `200 {status: "submitted"}`.

Хранилище: SQLite, путь `APP_DB` (по умолчанию `instance/app.db`, не коммитится).
