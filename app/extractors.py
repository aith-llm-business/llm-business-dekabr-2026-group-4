"""Экстракторы полей из переписки. Все реализуют один интерфейс:

    extract(messages: list[dict]) -> dict[name, {"value", "source", "confidence"}]

messages: [{"role": "client" | "manager", "text": str}, ...] в хронологическом порядке.
Более поздние сообщения перекрывают ранние (клиент исправил себя).

- baseline: регулярные выражения. Нижняя граница качества для сравнения.
- llm:      TODO(команда) — LLM со structured output по схеме из app/schema.py.
- llm_ner:  TODO(команда) — NER (например, Natasha) для ФИО/организаций + LLM для остального.
"""
import re

PATTERNS = {
    "phone": r"(?:\+7|8)[\s\-()]*\d{3}[\s\-()]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}",
    "email": r"[\w.+-]+@[\w-]+\.[\w.]+",
    "passport": r"(?:паспорт\D{0,20})(\d{2}\s?\d{2}\s?\d{6})",
    "birth_date": r"(?:родил[аси]*|д\.?\s?р\.?|дата рождения)\D{0,10}(\d{2}\.\d{2}\.\d{4})",
    "monthly_income": r"(?:доход|зарплат[аы]|получаю)\D{0,20}(\d[\d\s]*(?:тыс\.?|к)?)",
    "car_price": r"(?:стоит|стоимость|цена)\D{0,20}(\d[\d\s.,]*(?:млн\.?|тыс\.?|к)?)",
    "down_payment": r"(?:взнос|первоначальн\w*)\D{0,20}(\d[\d\s]*(?:тыс\.?|к)?)",
    "loan_term_months": r"(?:на|срок)\s*(\d{2})\s*мес",
    "car_year": r"(20[0-2]\d|199\d)\s*(?:г\.?|года)",
    "employment_months": r"(?:стаж|работаю)\D{0,15}(\d{1,3})\s*мес",
}


def baseline(messages: list[dict]) -> dict:
    out = {}
    for i, m in enumerate(messages):
        if m.get("role") != "client":
            continue
        text = m["text"]
        for name, pat in PATTERNS.items():
            for mo in re.finditer(pat, text, flags=re.IGNORECASE):
                val = mo.group(1) if mo.groups() else mo.group(0)
                out[name] = {"value": val.strip(), "source": {"message": i, "quote": mo.group(0)}, "confidence": 0.6}
    return out


def llm(messages: list[dict]) -> dict:  # pragma: no cover - реализует команда
    raise NotImplementedError("LLM-экстрактор ещё не реализован, см. TODO.md")


EXTRACTORS = {"baseline": baseline, "llm": llm}
