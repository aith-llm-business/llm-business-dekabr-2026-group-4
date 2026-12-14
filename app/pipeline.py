"""Оркестрация: извлечение → валидация → решение о дозапросе / передаче человеку."""
from .extractors import EXTRACTORS
from .schema import BY_NAME
from .validate import validate

CONFIDENCE_THRESHOLD = 0.5


def question_for(missing: list, errors: dict) -> str | None:
    """Один вопрос клиенту сразу по всем пропускам и ошибкам. Шаблон фиксированный.
    TODO(команда): опционально — LLM-переформулировка с сохранением списка полей."""
    if not missing and not errors:
        return None
    parts = [BY_NAME[n].label for n in missing] + [f"{BY_NAME[n].label} ({e.lower()})" for n, e in errors.items()]
    return "Чтобы оформить заявку, уточните, пожалуйста: " + "; ".join(parts) + "."


def run(messages: list[dict], extractor: str = "baseline") -> dict:
    extracted = EXTRACTORS[extractor](messages)
    raw = {k: v["value"] for k, v in extracted.items()}
    norm, errors, missing = validate(raw)
    fields = {
        k: {"value": v, "source": extracted[k]["source"], "confidence": extracted[k]["confidence"]}
        for k, v in norm.items()
    }
    low_conf = [k for k, v in fields.items() if v["confidence"] < CONFIDENCE_THRESHOLD]
    return {
        "fields": fields,
        "errors": errors,
        "missing": missing,
        "low_confidence": low_conf,
        "question": question_for(missing, errors),
        # Передача человеку: уверенность низкая. TODO(команда): лимит дозапросов, нестандартные случаи.
        "needs_human": bool(low_conf),
    }
