"""Полный путь одной реплики: выбор схемы → разбор реплики → черновик для менеджера.

Первый шаг, промпт и схемы берём из checkpoint_2 без изменений.
"""

import datetime as dt
import http.client
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "checkpoint_2"))

from form_service import TOOL, collect_context  # noqa: E402

ROUTE_PROMPT = (ROOT.parent / "checkpoint_2" / "prompt.md").read_text(encoding="utf-8")
EXTRACT_PROMPT = (ROOT / "extract_prompt.md").read_text(encoding="utf-8")
MAX_TOKENS = 4096
MAX_ATTEMPTS = 3  # сеть, 429 и 5xx
MAX_EXTRACTIONS = 2  # второй вызов, если ответ не прошёл проверку
TIMEOUT = 60

TEMPLATES = {
    "NEEDS_CLARIFICATION": (
        "Уточните, пожалуйста, что вам нужно: автокредит на покупку машины, рефинансирование "
        "действующего автокредита, лизинг или кредит под залог автомобиля, которым вы уже владеете?"
    ),
    "OUT_OF_SCOPE": (
        "Мы оформляем автокредиты, рефинансирование автокредитов, автолизинг и кредиты под залог "
        "своего автомобиля. По другому продукту вам ответит менеджер."
    ),
}


class PipelineError(Exception):
    pass


def load_key() -> str:
    """Ключ из окружения или из .env в корне репозитория."""
    names = ("DISPUTA_API_KEY", "OPENAI_API_KEY")
    values = {n: os.environ.get(n, "") for n in names}
    env = ROOT.parent / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() in names and not values[name.strip()]:
                values[name.strip()] = value.strip().strip("\"'")
    key = next((values[n] for n in names if values[n]), "")
    if not key:
        raise SystemExit("Задайте DISPUTA_API_KEY в окружении или в файле .env")
    return key


def http_post(body: dict, key: str) -> tuple[int, dict, dict]:
    client = http.client.HTTPSConnection("disputa.ru", timeout=TIMEOUT)
    try:
        client.request(
            "POST",
            "/api/llm/v1/chat/completions",
            json.dumps(body),
            {"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        response = client.getresponse()
        raw = response.read()
        headers = {k.lower(): v for k, v in response.getheaders()}
        try:
            data = json.loads(raw)
        except ValueError:
            data = {"error": raw[:300].decode("utf-8", "replace")}
        return response.status, headers, data
    finally:
        client.close()


def call_model(step, model, messages, calls, post, sleep, tools=None) -> dict:
    """Вызов с повторами. Каждая попытка попадает в журнал, даже неудачная."""
    body = {"model": model, "messages": messages, "max_tokens": MAX_TOKENS}
    if tools:
        body.update(tools=tools, tool_choice="auto")
    for attempt in range(1, MAX_ATTEMPTS + 1):
        start = time.monotonic()
        entry = {"step": step, "attempt": attempt}
        calls.append(entry)
        try:
            status, headers, data = post(body)
        except (OSError, http.client.HTTPException) as error:
            status, headers, data = None, {}, {"error": type(error).__name__}
        entry["seconds"] = round(time.monotonic() - start, 3)
        entry["http_status"] = status
        cost = headers.get("x-litellm-response-cost")
        entry["cost_usd"] = float(cost) if cost else None
        usage = data.get("usage") or {}
        entry["input_tokens"] = usage.get("prompt_tokens")
        entry["output_tokens"] = usage.get("completion_tokens")
        entry["usage"] = usage or None
        if status == 200 and data.get("choices"):
            choice = data["choices"][0]
            entry["served_model"] = data.get("model")
            entry["provider"] = data.get("provider")
            entry["finish_reason"] = choice.get("finish_reason")
            entry["content"] = choice["message"].get("content")
            return choice["message"]
        entry["error"] = str(data.get("error"))[:300]
        if status is not None and status != 429 and status < 500:
            break
        if attempt < MAX_ATTEMPTS:
            sleep(2**attempt)
    raise PipelineError(f"{step}: {entry['error']}")


def flat(text) -> str:
    return " ".join(str(text).casefold().split())


def valid_value(group: dict, value) -> bool:
    kind = group["value_type"]
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == "enum":
        return not isinstance(value, bool) and value in group["allowed_values"]
    if kind == "positive_usd":
        return number and value > 0
    if kind == "nonnegative_usd":
        return number and value >= 0
    if kind == "positive_int":
        return number and value > 0 and value == int(value)
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "date_iso":
        try:
            return dt.date.fromisoformat(value).isoformat() == value
        except (TypeError, ValueError):
            return False
    if kind == "string":
        return isinstance(value, str) and bool(value.strip())
    raise ValueError(f"Неизвестный тип {kind}")


def parse_known(content, groups: list, message: str) -> tuple[dict, list]:
    """Проверяет ответ модели. Недопустимое значение (например, −1000) спросим у клиента заново."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", (content or "").strip())
    try:
        data = json.loads(text)
    except ValueError as error:
        raise PipelineError("Ответ не JSON") from error
    if not isinstance(data, dict) or not isinstance(data.get("known"), dict):
        raise PipelineError("Нет объекта known")
    by_id = {g["group_id"]: g for g in groups}
    known, rejected = {}, []
    for group_id, item in data["known"].items():
        if group_id not in by_id:
            raise PipelineError(f"Неизвестная группа {group_id}")
        if not isinstance(item, dict) or not {"value", "quote"} <= set(item):
            raise PipelineError(f"{group_id}: нужны value и quote")
        if item["value"] is None:
            continue
        if not flat(item["quote"]) or flat(item["quote"]) not in flat(message):
            raise PipelineError(f"{group_id}: цитаты нет в реплике")
        if valid_value(by_id[group_id], item["value"]):
            known[group_id] = {"value": item["value"], "quote": item["quote"]}
        else:
            rejected.append(group_id)
    return known, rejected


def build_draft(form: dict, known: dict, rejected: list) -> dict:
    missing = [g for g in form["starter_groups"] if g["group_id"] not in known]
    if missing:
        reply = "Чтобы продолжить заявку, ответьте, пожалуйста:\n" + "\n".join(
            f"{i}. {g['question_ru']}" for i, g in enumerate(missing, 1)
        )
    else:
        reply = "Спасибо, данных для начала заявки достаточно. Менеджер проверит черновик."
    return {
        "form_id": form["form_id"],
        "product": form["product"],
        "known": known,
        "rejected": rejected,
        "missing": [g["group_id"] for g in missing],
        "reply": reply,
    }


def total(calls: list, name: str):
    """Сумма по попыткам. None, если значение неизвестно хотя бы для одной."""
    values = [c.get(name) for c in calls]
    return None if not values or None in values else sum(values)


def run_case(row: dict, model: str, post, sleep=time.sleep) -> dict:
    """Один запуск: от получения реплики до черновика или ошибки."""
    message = row["user_message"]
    calls, tool_calls = [], []
    route = context = result = error = None
    start = time.monotonic()
    try:
        answer = call_model(
            "route",
            model,
            [{"role": "system", "content": ROUTE_PROMPT}, {"role": "user", "content": message}],
            calls,
            post,
            sleep,
            [TOOL],
        )
        tool_calls, form, route = collect_context(answer)
        if form:
            context = {"form_id": form["form_id"], "schema_sha256": form["schema_sha256"]}
            keys = ("group_id", "question_ru", "value_type", "allowed_values")
            groups = [{k: g[k] for k in keys if k in g} for g in form["starter_groups"]]
            prompt = json.dumps(
                {"product": form["product"], "groups": groups, "client_message": message},
                ensure_ascii=False,
            )
            for extraction in range(1, MAX_EXTRACTIONS + 1):
                answer = call_model(
                    "extract",
                    model,
                    [{"role": "system", "content": EXTRACT_PROMPT}, {"role": "user", "content": prompt}],
                    calls,
                    post,
                    sleep,
                )
                try:
                    known, rejected = parse_known(
                        answer.get("content"), form["starter_groups"], message
                    )
                    result = build_draft(form, known, rejected)
                    break
                except PipelineError as problem:
                    calls[-1]["error"] = str(problem)
                    if extraction == MAX_EXTRACTIONS:
                        raise
        elif route in TEMPLATES:
            result = {"status": route, "reply": TEMPLATES[route]}
        else:
            raise PipelineError("Модель не выбрала форму и не вернула статус")
    except PipelineError as problem:
        error = str(problem)
    return {
        "case_id": row["case_id"],
        "model": model,
        "status": "error" if error else "ok",
        "error": error,
        "seconds": round(time.monotonic() - start, 3),
        "api_calls": len(calls),
        "input_tokens": total(calls, "input_tokens"),
        "output_tokens": total(calls, "output_tokens"),
        "cost_usd": total(calls, "cost_usd"),
        "route": route,
        "tool_calls": tool_calls,
        "context": context,
        "result": result,
        "calls": calls,
    }
