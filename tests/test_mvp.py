"""Поведение MVP на контрольном кейсе и правила валидации."""
from app.pipeline import run
from app.validate import validate


def test_control_case_expected_form_is_valid(control_case):
    norm, errors, missing = validate(control_case["expected"])
    assert errors == {} and missing == []
    assert norm == control_case["expected"]


def test_baseline_extracts_structured_fields(control_case):
    out = run(control_case["messages"], "baseline")
    exp = control_case["expected"]
    for name in ("phone", "email", "passport", "birth_date", "monthly_income", "loan_term_months"):
        assert out["fields"][name]["value"] == exp[name], name


def test_later_message_overrides_earlier(control_case):
    out = run(control_case["messages"], "baseline")
    assert out["fields"]["down_payment"]["value"] == 400_000


def test_missing_fields_produce_single_question():
    out = run([{"role": "client", "text": "Хочу авто в кредит, телефон +7 900 111 22 33"}])
    assert "full_name" in out["missing"] and "phone" not in out["missing"]
    assert out["question"] and out["question"].count("?") <= 1


def test_validation_rules():
    _, errors, _ = validate({"birth_date": "01.01.2015", "down_payment": "2 млн", "car_price": "1 млн",
                             "loan_term_months": "120", "passport": "12 34", "phone": "123"})
    assert set(errors) >= {"birth_date", "down_payment", "loan_term_months", "passport", "phone"}


def test_manager_messages_are_ignored():
    out = run([{"role": "manager", "text": "Наш телефон +7 495 000 00 00"}])
    assert "phone" not in out["fields"]
