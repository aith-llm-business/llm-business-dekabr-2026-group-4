"""Схема анкеты автокредита: единый источник правды для экстракторов, валидации и UI.

TODO(команда): сверить состав полей с анкетой автокредита из FormGym и при необходимости
расширить. Изменение схемы согласовывается с командой (см. AGENTS.md).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    type: str  # str | date | int | money | phone | email | passport
    required: bool = True


FIELDS: list[Field] = [
    Field("full_name", "ФИО", "str"),
    Field("birth_date", "Дата рождения", "date"),
    Field("phone", "Телефон", "phone"),
    Field("email", "Email", "email", required=False),
    Field("passport", "Серия и номер паспорта", "passport"),
    Field("employer", "Место работы", "str"),
    Field("employment_months", "Стаж на текущем месте, мес.", "int"),
    Field("monthly_income", "Ежемесячный доход, ₽", "money"),
    Field("car_make", "Марка автомобиля", "str"),
    Field("car_model", "Модель автомобиля", "str"),
    Field("car_year", "Год выпуска", "int"),
    Field("car_price", "Стоимость автомобиля, ₽", "money"),
    Field("down_payment", "Первоначальный взнос, ₽", "money"),
    Field("loan_term_months", "Срок кредита, мес.", "int"),
]

BY_NAME = {f.name: f for f in FIELDS}
REQUIRED = [f.name for f in FIELDS if f.required]
