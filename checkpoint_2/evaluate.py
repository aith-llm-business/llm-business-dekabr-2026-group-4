"""Сравнение журнала запуска с эталонами. Сеть и ключ не нужны."""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).parent


def read_rows(path: Path) -> dict:
    rows = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        key = row["case_id"]
        if key in rows:
            raise ValueError(f"{path}: повтор {key}")
        rows[key] = row
    return rows


def evaluate(gold: dict, predictions: dict) -> dict:
    if predictions.keys() != gold.keys():
        raise ValueError("Различаются case_id в эталонах и результатах")
    correct_calls = correct_forms = correct_skips = correct_routes = matched = 0
    passed = 0
    for key, expected in gold.items():
        actual = predictions[key]
        route = expected["expected_form_id"] or expected["expected_status"]
        calls_ok = actual["tool_calls"] == expected["expected_tool_calls"]
        context_ok = actual["context"] == expected["expected_context"]
        route_ok = actual["route"] == route
        correct_calls += calls_ok
        correct_routes += route_ok
        if expected["expected_form_id"]:
            matched += 1
            correct_forms += context_ok
        else:
            correct_skips += calls_ok
        if calls_ok and context_ok and route_ok:
            passed += 1
        else:
            print(
                f"{key} ({expected['category']}): ожидали {route}, получили {actual['route']}, "
                f"вызов={calls_ok}, контекст={context_ok}"
            )

    total = len(gold)
    return {
        "Точный вызов или его отсутствие": (correct_calls, total),
        "Правильная схема при известном продукте": (correct_forms, matched),
        "Нет вызова, когда он не нужен": (correct_skips, total - matched),
        "Верный маршрут из шести": (correct_routes, total),
        "Выполнены все условия": (passed, total),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["validation", "test"])
    parser.add_argument("predictions", type=Path)
    args = parser.parse_args()
    gold = read_rows(ROOT / "datasets" / f"{args.split}_gold.jsonl")
    predictions = read_rows(args.predictions)
    for name, (hits, total) in evaluate(gold, predictions).items():
        print(f"{name}: {hits}/{total} ({hits / total:.2%})")

    rows = predictions.values()
    print("Токены на входе:", sum(r["input_tokens"] for r in rows))
    print("Токены на выходе:", sum(r["output_tokens"] for r in rows))
    if all(r["cost_usd"] is not None for r in rows):
        print(f"Расход: ${sum(r['cost_usd'] for r in rows):.7f}")
    print(f"Среднее время запроса: {sum(r['seconds'] for r in rows) / len(rows):.2f} с")


if __name__ == "__main__":
    main()
