"""Локальная загрузка одной схемы из архива команды."""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).parent
TOOL = json.loads((ROOT / "tool_contract.json").read_text(encoding="utf-8"))
FORM_IDS = TOOL["function"]["parameters"]["properties"]["form_id"]["enum"]


def get_form_schema(form_id: str) -> dict:
    if form_id not in FORM_IDS:
        raise ValueError("Неизвестная форма")
    form = json.loads((ROOT / "forms" / f"{form_id}.json").read_text(encoding="utf-8"))
    expected = form.pop("schema_sha256")
    payload = json.dumps(form, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    actual = hashlib.sha256(payload.encode()).hexdigest()
    if form["form_id"] != form_id or actual != expected:
        raise ValueError(f"Изменилась схема {form_id}")
    return {**form, "schema_sha256": actual}


def collect_context(message: dict) -> tuple[list, dict | None, str]:
    """Возвращает запросы модели, полную схему и решение о маршруте."""
    calls = []
    for item in message.get("tool_calls") or []:
        fn = item.get("function") or {}
        args = fn.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                pass  # Сохраняем исходную строку в журнале как некорректный аргумент.
        calls.append({"name": fn.get("name"), "arguments": args})

    if not calls:
        status = (message.get("content") or "").strip()
        if status in ("NEEDS_CLARIFICATION", "OUT_OF_SCOPE"):
            return [], None, status
        return [], None, "INVALID"

    args = calls[0]["arguments"]
    if (
        len(calls) != 1
        or calls[0]["name"] != "get_form_schema"
        or not isinstance(args, dict)
        or set(args) != {"form_id"}
        or args["form_id"] not in FORM_IDS
    ):
        return calls, None, "INVALID"
    form = get_form_schema(args["form_id"])
    return calls, form, form["form_id"]
