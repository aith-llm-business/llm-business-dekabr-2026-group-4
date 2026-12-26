"""Прогон одной модели по репликам checkpoint_2. Уже записанные примеры пропускаем."""

import argparse
import datetime as dt
import json
import time
from pathlib import Path

from pipeline import ROOT, http_post, load_key, run_case

DATASETS = ROOT.parent / "checkpoint_2" / "datasets"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--limit", type=int, help="сколько примеров взять из каждого набора")
    parser.add_argument("--out", type=Path, default=ROOT / "results")
    parser.add_argument("--interval", type=float, default=1.1, help="секунд на один вызов API; при N параллельных прогонах — 1.1 × N")
    args = parser.parse_args()
    key = load_key()
    rows = []
    for split in ("validation", "test"):
        lines = (DATASETS / f"{split}_inputs.jsonl").read_text(encoding="utf-8").splitlines()
        if args.limit:
            lines = lines[:: max(1, len(lines) // args.limit)][: args.limit]
        rows += [json.loads(line) for line in lines]
    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / (args.model.replace("/", "__") + ".jsonl")
    done = set()
    if path.exists():
        done = {json.loads(s)["case_id"] for s in path.read_text(encoding="utf-8").splitlines()}
    with path.open("a", encoding="utf-8", newline="\n") as out:
        for row in rows:
            if row["case_id"] in done:
                continue
            start = time.monotonic()
            result = run_case(row, args.model, lambda body: http_post(body, key))
            # Ошибки доступа относятся к ключу, а не к модели: прогон надо остановить.
            if result["calls"][-1]["http_status"] in (401, 402, 403):
                raise SystemExit(f"Остановка: {result['error']}")
            result = {"started_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), **result}
            print(json.dumps(result, ensure_ascii=False), file=out, flush=True)
            print(result["case_id"], result["status"], result["route"], result["seconds"], result["cost_usd"], result["error"] or "", flush=True)
            # Лимит Disputa — 60 запросов в минуту. Пауза не входит во время запуска.
            time.sleep(max(0, args.interval * result["api_calls"] - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
