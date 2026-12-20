"""Проверки без обращений к Disputa."""

import io
import json
import unittest
from contextlib import redirect_stdout

from evaluate import evaluate, read_rows
from form_service import ROOT, collect_context, get_form_schema


def call(arguments):
    return {"function": {"name": "get_form_schema", "arguments": json.dumps(arguments)}}


class RoutingTests(unittest.TestCase):
    def test_real_call_returns_schema(self):
        message = {"tool_calls": [call({"form_id": "al_7"})]}
        calls, form, route = collect_context(message)
        self.assertEqual(route, "al_7")
        self.assertEqual(calls[0]["arguments"], {"form_id": route})
        self.assertEqual(form["form_id"], route)
        self.assertEqual(len(form["fields"]), 49)

    def test_no_call(self):
        for status in ("NEEDS_CLARIFICATION", "OUT_OF_SCOPE"):
            self.assertEqual(collect_context({"content": status}), ([], None, status))
        fake = {"content": 'get_form_schema({"form_id":"al_7"})'}
        self.assertEqual(collect_context(fake), ([], None, "INVALID"))

    def test_reject_bad_calls(self):
        valid = call({"form_id": "al_3"})
        for items in (
            [valid, valid],
            [call({"form_id": "../al_3"})],
            [call({"form_id": "al_3", "extra": 0})],
            [{"function": {"name": "get_form_schema", "arguments": "{"}}],
        ):
            with self.subTest(items=items):
                calls, form, route = collect_context({"tool_calls": items})
                self.assertEqual(len(calls), len(items))
                self.assertIsNone(form)
                self.assertEqual(route, "INVALID")

    def test_empty_call_list_is_not_a_valid_clarification(self):
        gold = read_rows(ROOT / "datasets" / "validation_gold.jsonl")
        key = next(k for k, v in gold.items() if v["expected_status"] == "NEEDS_CLARIFICATION")
        empty = {"tool_calls": [], "context": None, "route": "INVALID"}
        with redirect_stdout(io.StringIO()):
            scores = evaluate({key: gold[key]}, {key: empty})
        self.assertEqual(scores["Точный вызов или его отсутствие"], (1, 1))
        self.assertEqual(scores["Выполнены все условия"], (0, 1))

    def test_incomplete_run_is_not_scored(self):
        with self.assertRaises(ValueError):
            evaluate({"id": {}}, {})

    def test_data_and_contexts(self):
        messages = set()
        for split, size in (("validation", 100), ("test", 60)):
            inputs = read_rows(ROOT / "datasets" / f"{split}_inputs.jsonl")
            gold = read_rows(ROOT / "datasets" / f"{split}_gold.jsonl")
            self.assertEqual(len(inputs), size)
            self.assertEqual(inputs.keys(), gold.keys())
            for key, row in inputs.items():
                self.assertEqual(set(row), {"case_id", "user_message"})
                text = " ".join(row["user_message"].casefold().split())
                self.assertNotIn(text, messages)
                messages.add(text)
                case = gold[key]
                fid = case["expected_form_id"]
                if fid:
                    form = get_form_schema(fid)
                    self.assertEqual(
                        case["expected_context"]["schema_sha256"], form["schema_sha256"]
                    )
                    self.assertEqual(
                        case["expected_tool_calls"],
                        [{"name": "get_form_schema", "arguments": {"form_id": fid}}],
                    )
                else:
                    self.assertIsNone(case["expected_context"])
                    self.assertEqual(case["expected_tool_calls"], [])


if __name__ == "__main__":
    unittest.main()
