"""Прогон экстрактора по golden set и подсчёт field-level метрик.

    python -m eval.run_eval --extractor baseline

Golden set: data/golden/*.json в формате control_case.json ({messages, expected}).
TODO(команда): добавить стоимость/латентность LLM, сохранение отчёта в eval/results/.
"""
import argparse
import json
from pathlib import Path

from app.pipeline import run
from app.schema import FIELDS

GOLDEN = Path(__file__).resolve().parents[1] / "data" / "golden"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractor", default="baseline")
    args = ap.parse_args()

    cases = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(GOLDEN.glob("*.json"))]
    per_field = {f.name: [0, 0] for f in FIELDS}  # [верно, всего]
    full = 0
    for c in cases:
        got = {k: v["value"] for k, v in run(c["messages"], args.extractor)["fields"].items()}
        ok_all = True
        for name, exp in c["expected"].items():
            hit = got.get(name) == exp
            per_field[name][0] += hit
            per_field[name][1] += 1
            ok_all &= hit
        full += ok_all

    total_ok = sum(v[0] for v in per_field.values())
    total = sum(v[1] for v in per_field.values())
    print(f"extractor={args.extractor} cases={len(cases)}")
    print(f"field accuracy: {total_ok}/{total} = {total_ok / max(total, 1):.1%}")
    print(f"fully correct forms: {full}/{len(cases)}")
    for name, (ok, n) in per_field.items():
        if n:
            print(f"  {name:20s} {ok}/{n}")


if __name__ == "__main__":
    main()
