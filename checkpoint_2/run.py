"""Один запрос на реплику. Эталоны читает только evaluate.py."""

import argparse
import http.client
import json
import os
import time

from form_service import ROOT, TOOL, collect_context

MODEL = "claude-haiku-5-5"
PROMPT = (ROOT / "prompt.md").read_text(encoding="utf-8")


def request(text: str, max_tokens: int) -> tuple[dict, float | None]:
    body = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": PROMPT},
            {"role": "user", "content": text},
        ],
        "tools": [TOOL],
        "tool_choice": "auto",
        "max_tokens": max_tokens,
    }
    headers = {
        "Authorization": "Bearer " + os.environ["DISPUTA_API_KEY"],
        "Content-Type": "application/json",
    }
    client = http.client.HTTPSConnection("disputa.ru", timeout=60)
    try:
        client.request("POST", "/api/llm/v1/chat/completions", json.dumps(body), headers)
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Disputa HTTP {response.status}")
        cost = response.getheader("X-Litellm-Response-Cost")
        return json.load(response), float(cost) if cost else None
    finally:
        client.close()


def predict(row: dict, max_tokens: int) -> dict:
    start = time.monotonic()
    reply, cost = request(row["user_message"], max_tokens)
    choice = reply["choices"][0]
    calls, form, route = collect_context(choice["message"])
    context = None
    if form:
        context = {"form_id": form["form_id"], "schema_sha256": form["schema_sha256"]}
    return {
        "case_id": row["case_id"],
        "route": route,
        "tool_calls": calls,
        "context": context,
        "model": reply["model"],
        "finish_reason": choice["finish_reason"],
        "input_tokens": reply["usage"]["prompt_tokens"],
        "output_tokens": reply["usage"]["completion_tokens"],
        "cost_usd": cost,
        "seconds": round(time.monotonic() - start, 3),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["validation", "test"])
    parser.add_argument("output", help="JSONL для нового прогона или продолжения прерванного")
    parser.add_argument("--max-tokens", type=int, default=1024)
    args = parser.parse_args()
    inputs = ROOT / "datasets" / f"{args.split}_inputs.jsonl"
    with open(args.output, "a+", encoding="utf-8") as out:
        out.seek(0)
        done = {json.loads(line)["case_id"] for line in out}
        for line in inputs.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["case_id"] in done:
                continue
            start = time.monotonic()
            result = predict(row, args.max_tokens)
            print(json.dumps(result, ensure_ascii=False), file=out, flush=True)
            print(result["case_id"], result["route"], flush=True)
            # У Disputa лимит 60 запросов в минуту.
            time.sleep(max(0, 1.1 - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
