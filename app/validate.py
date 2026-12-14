"""Нормализация и валидация полей правилами. Не использует LLM: детерминированный контроль."""
import re
from datetime import date, datetime

from .schema import BY_NAME, REQUIRED

TODAY = date(2026, 12, 10)  # фиксируем для воспроизводимости тестов; в проде заменить на date.today()


def _digits(s) -> str:
    return re.sub(r"\D", "", str(s))


def normalize(name: str, value):
    """Приводит значение к каноническому виду. Возвращает (value, error|None)."""
    if value in (None, ""):
        return None, None
    t = BY_NAME[name].type
    try:
        if t == "phone":
            d = _digits(value)
            if len(d) == 11 and d[0] in "78":
                d = d[1:]
            if len(d) != 10:
                return value, "Телефон должен содержать 10 цифр после +7"
            return "+7" + d, None
        if t == "email":
            v = str(value).strip().lower()
            return (v, None) if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", v) else (v, "Некорректный email")
        if t == "passport":
            d = _digits(value)
            return (f"{d[:4]} {d[4:]}", None) if len(d) == 10 else (value, "Паспорт: 4 цифры серии и 6 цифр номера")
        if t == "date":
            for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y"):
                try:
                    return datetime.strptime(str(value).strip(), fmt).date().isoformat(), None
                except ValueError:
                    pass
            return value, "Дата в формате ДД.ММ.ГГГГ"
        if t in ("int", "money"):
            s = str(value).lower().replace(" ", "").replace(" ", "").replace(",", ".")
            mult = 1
            if s.endswith(("тыс", "тыс.", "к", "k")):
                mult, s = 1000, re.sub(r"(тыс\.?|к|k)$", "", s)
            elif s.endswith(("млн", "млн.")):
                mult, s = 1_000_000, re.sub(r"млн\.?$", "", s)
            return int(round(float(re.sub(r"[^\d.]", "", s)) * mult)), None
        return str(value).strip(), None
    except (ValueError, TypeError):
        return value, "Не удалось распознать значение"


def check(fields: dict) -> dict:
    """Проверки между полями. fields: name -> нормализованное значение. Возвращает name -> ошибка."""
    err = {}
    bd = fields.get("birth_date")
    if bd:
        b = date.fromisoformat(bd)
        age = TODAY.year - b.year - ((TODAY.month, TODAY.day) < (b.month, b.day))
        if not 21 <= age <= 75:
            err["birth_date"] = "Возраст заёмщика должен быть от 21 до 75 лет"
    y = fields.get("car_year")
    if y is not None and not 1990 <= y <= TODAY.year + 1:
        err["car_year"] = "Год выпуска вне допустимого диапазона"
    p, dp = fields.get("car_price"), fields.get("down_payment")
    if p is not None and dp is not None and dp >= p:
        err["down_payment"] = "Взнос должен быть меньше стоимости автомобиля"
    t = fields.get("loan_term_months")
    if t is not None and not 12 <= t <= 96:
        err["loan_term_months"] = "Срок кредита от 12 до 96 месяцев"
    inc = fields.get("monthly_income")
    if inc is not None and inc <= 0:
        err["monthly_income"] = "Доход должен быть положительным"
    return err


def validate(raw: dict) -> tuple[dict, dict, list]:
    """raw: name -> значение (как извлёк экстрактор).
    Возвращает (normalized, errors, missing_required)."""
    norm, errors = {}, {}
    for name, value in raw.items():
        if name not in BY_NAME:
            continue
        v, e = normalize(name, value)
        if v is not None:
            norm[name] = v
        if e:
            errors[name] = e
    ok = {k: v for k, v in norm.items() if k not in errors}
    errors.update(check(ok))
    missing = [n for n in REQUIRED if n not in norm]
    return norm, errors, missing
