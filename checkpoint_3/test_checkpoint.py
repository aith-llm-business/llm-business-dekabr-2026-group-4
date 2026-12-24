"""Проверки без сети: модель заменена заглушкой."""

import json
import unittest

from analyze import call_cost, crossing, load_gold, quantile, server_model, solved, summarize
from pipeline import run_case

MESSAGE = {"case_id": "TEST", "user_message": "Нужен кредит на новую машину: 12000 USD, срок 12 месяцев."}


def reply(content=None, form=None, status=200, cost="0.0001"):
    message = {"content": content}
    if form:
        message["tool_calls"] = [{"function": {"name": "get_form_schema", "arguments": json.dumps({"form_id": form})}}]
    data = {"model": "stub", "choices": [{"message": message, "finish_reason": "stop"}], "usage": {"prompt_tokens": 100, "completion_tokens": 10}}
    if status != 200:
        data = {"error": "сбой"}
    return status, {"x-litellm-response-cost": cost} if cost else {}, data


def known(**items):
    return json.dumps({"known": {k: {"value": v, "quote": q} for k, (v, q) in items.items()}}, ensure_ascii=False)


def run(*answers, row=MESSAGE):
    queue = list(answers)
    result = run_case(row, "stub", lambda body: queue.pop(0), sleep=lambda s: None)
    assert not queue, "Не все ответы заглушки использованы"
    return result


class PipelineTests(unittest.TestCase):
    def test_draft_and_question(self):
        row = run(reply(form="al_7"), reply(known(loan_amount=(12000, "12000 USD"), term_months=(12, "12 месяцев"))))
        self.assertEqual((row["status"], row["api_calls"], row["input_tokens"], row["output_tokens"]), ("ok", 2, 200, 20))
        self.assertAlmostEqual(row["cost_usd"], 0.0002)
        self.assertEqual(set(row["result"]["known"]), {"loan_amount", "term_months"})
        self.assertIn("full_name", row["result"]["missing"])
        self.assertIn("1. ", row["result"]["reply"])

    def test_no_form_needs_one_call(self):
        row = run(reply("NEEDS_CLARIFICATION"))
        self.assertEqual((row["status"], row["api_calls"]), ("ok", 1))
        self.assertTrue(row["result"]["reply"])

    def test_invented_quote_is_retried_and_paid(self):
        bad = reply(known(loan_amount=(5000, "5000 USD")))
        row = run(reply(form="al_7"), bad, reply(known()))
        self.assertEqual((row["status"], row["api_calls"]), ("ok", 3))
        self.assertAlmostEqual(row["cost_usd"], 0.0003)
        self.assertEqual(run(reply(form="al_7"), bad, bad)["status"], "error")

    def test_impossible_value_is_asked_again(self):
        row = run(reply(form="al_7"), reply(known(term_months=(13, "12 месяцев"))))
        self.assertEqual(row["result"]["rejected"], ["term_months"])
        self.assertIn("term_months", row["result"]["missing"])

    def test_network_retry_keeps_unknown_cost(self):
        row = run(reply(status=503, cost=None), reply("OUT_OF_SCOPE"))
        self.assertEqual((row["status"], row["api_calls"]), ("ok", 2))
        self.assertIsNone(row["cost_usd"])
        self.assertEqual(run(reply(status=400, cost=None))["status"], "error")


class AnalysisTests(unittest.TestCase):
    def test_quantile_and_cost(self):
        self.assertEqual(quantile([4, 1, 3, 2], 0.5), 2.5)
        self.assertAlmostEqual(quantile(range(101), 0.95), 95)
        tariff = {"input": 1, "output": 2}
        self.assertEqual(call_cost({"cost_usd": 0.5, "input_tokens": 1, "output_tokens": 1}, tariff), 0.5)
        self.assertAlmostEqual(call_cost({"cost_usd": None, "input_tokens": 100, "output_tokens": 10}, tariff), 0.00012)
        self.assertIsNone(call_cost({"cost_usd": None}, tariff))

    def test_failed_runs_raise_price_of_solved(self):
        gold = load_gold()
        case = next(k for k, v in gold.items() if v["expected_status"] == "OUT_OF_SCOPE")
        item = {"case_id": case, "user_message": "Ипотека"}
        rows = [run(reply("OUT_OF_SCOPE"), row=item), run(reply("NEEDS_CLARIFICATION"), row=item)]
        self.assertEqual([solved(r, gold) for r in rows], [True, False])
        self.assertAlmostEqual(summarize(rows, gold, None)["per_solved_usd"], 0.0002)
        self.assertIsNone(summarize(rows[1:], gold, None)["per_solved_usd"])

    def test_server_capacity_and_crossing(self):
        s = dict(purchase_rub=3600, lifetime_months=36, hosting_rub_month=100, admin_hours_month=1, admin_rub_hour=100,
                 load_kw=1, electricity_rub_kwh=10, external_rub_task=0, prefill_tokens_s=1000, decode_tokens_s=100,
                 hours_day=10, days_month=30, peak_factor=3)
        model = server_model({"solved": 5, "runs": 10, "mean_in": 1000, "mean_out": 100}, {"server": s})
        self.assertAlmostEqual(model["fixed"], 300)
        self.assertAlmostEqual(model["seconds"], 4)
        self.assertAlmostEqual(model["capacity"], 90000)
        self.assertAlmostEqual(model["variable"], 4 / 3600 * 10)
        self.assertAlmostEqual(crossing({"fixed": 300, "variable": 1}, 4), 100)
        self.assertIsNone(crossing({"fixed": 300, "variable": 1}, 1))


if __name__ == "__main__":
    unittest.main()
