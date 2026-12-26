"""Считает по журналу квантили, стоимость, окупаемость сервера и график. Сеть не нужна."""

import argparse
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CP2 = ROOT.parent / "checkpoint_2" / "datasets"
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(s) for s in path.read_text(encoding="utf-8").splitlines() if s.strip()]


def load_gold() -> dict:
    return {r["case_id"]: r for s in ("validation", "test") for r in read_jsonl(CP2 / f"{s}_gold.jsonl")}


def solved(row: dict, gold: dict) -> bool:
    """Задача решена: нет ошибки, маршрут и вызов функции верны, есть ответ для сотрудника."""
    case = gold[row["case_id"]]
    return (
        row["status"] == "ok"
        and row["route"] == (case["expected_form_id"] or case["expected_status"])
        and row["tool_calls"] == case["expected_tool_calls"]
        and bool((row["result"] or {}).get("reply", "").strip())
    )


def quantile(values: list, q: float) -> float:
    """Линейная интерполяция между соседними значениями: позиция (n − 1)·q."""
    values = sorted(values)
    position = (len(values) - 1) * q
    low = math.floor(position)
    high = math.ceil(position)
    return values[low] + (values[high] - values[low]) * (position - low)


def call_cost(call: dict, tariff: dict | None):
    """Стоимость из ответа Disputa. Если её нет, считаем по тарифу. None — неизвестна."""
    if call.get("cost_usd") is not None:
        return call["cost_usd"]
    if tariff and call.get("input_tokens") is not None and call.get("output_tokens") is not None:
        return (call["input_tokens"] * tariff["input"] + call["output_tokens"] * tariff["output"]) / 1e6
    return None


def summarize(rows: list, gold: dict, tariff: dict | None) -> dict:
    costs = [call_cost(c, tariff) for r in rows for c in r["calls"]]
    total_tokens = [
        r["input_tokens"] + r["output_tokens"]
        for r in rows
        if r["input_tokens"] is not None and r["output_tokens"] is not None
    ]
    series = {
        "Время, с": [r["seconds"] for r in rows],
        "Входные токены": [r["input_tokens"] for r in rows if r["input_tokens"] is not None],
        "Выходные токены": [r["output_tokens"] for r in rows if r["output_tokens"] is not None],
        "Всего токенов": total_tokens,
    }
    count = sum(solved(r, gold) for r in rows)
    spend = sum(c for c in costs if c is not None)
    return {
        "runs": len(rows),
        "solved": count,
        "errors": sum(r["status"] == "error" for r in rows),
        "calls": len(costs),
        "retries": sum(c["attempt"] > 1 for r in rows for c in r["calls"]),
        "unknown_cost": costs.count(None),
        "unknown_tokens": len(rows) - len(total_tokens),
        "spend_usd": spend,
        "per_solved_usd": spend / count if count else None,
        "quantiles": {k: [quantile(v, q) for q in (0.5, 0.9, 0.95)] if v else None for k, v in series.items()},
        "mean_in": statistics.fmean(series["Входные токены"]) if series["Входные токены"] else None,
        "mean_out": statistics.fmean(series["Выходные токены"]) if series["Выходные токены"] else None,
    }


def server_model(stats: dict, econ: dict) -> dict | None:
    """Постоянные расходы и мощность одного сервера для открытой модели."""
    if not stats["solved"] or stats["mean_in"] is None or stats["mean_out"] is None:
        return None
    s = econ["server"]
    fixed = (
        s["purchase_rub"] / s["lifetime_months"]
        + s["hosting_rub_month"]
        + s["admin_hours_month"] * s["admin_rub_hour"]
    )
    gpu_seconds = stats["mean_in"] / s["prefill_tokens_s"] + stats["mean_out"] / s["decode_tokens_s"]
    per_solved_seconds = gpu_seconds * stats["runs"] / stats["solved"]
    hours = s["hours_day"] * s["days_month"]
    capacity = hours * 3600 / per_solved_seconds / s["peak_factor"]
    variable = per_solved_seconds / 3600 * s["load_kw"] * s["electricity_rub_kwh"] + s["external_rub_task"]
    return {"fixed": fixed, "variable": variable, "capacity": capacity, "seconds": per_solved_seconds}


def crossing(server: dict, api_rub: float) -> float | None:
    """Объём, выше которого сервер дешевле. None, если переменные расходы API не выше."""
    difference = api_rub - server["variable"]
    return server["fixed"] / difference if difference > 0 else None


def fmt(value, digits=0) -> str:
    return "—" if value is None else f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def chart(api: dict, server: dict | None, econ: dict, open_model: str) -> str:
    """Месячные расходы: X — логарифм числа решённых задач, Y — рубли."""
    fixed, need = econ["fixed_rub_month"], econ["tasks_month"]
    ends = [need * 100]
    crosses = []
    if server:
        ends.append(server["capacity"] * 1.5)
        cheapest = min(api, key=api.get)
        for name in dict.fromkeys((open_model, cheapest)):
            x = crossing(server, api[name]) if name in api else None
            if x and x <= server["capacity"]:
                crosses.append((name, x))
    x_low, x_high = 100, 10 ** math.ceil(math.log10(max(ends)))
    server_total = fixed + (server["fixed"] + server["variable"] * server["capacity"] if server else 0)
    y_high = max(server_total * 1.8, fixed * 1.5)
    step = 10 ** math.floor(math.log10(y_high / 4))
    step = next(step * k for k in (1, 2, 5, 10) if y_high / (step * k) <= 6)
    left, top, width, height = 90, 120, 860, 400

    def px(x):
        return left + width * math.log10(x / x_low) / math.log10(x_high / x_low)

    def py(y):
        return top + height * (1 - y / y_high)

    names = list(api) + (["server"] if server else [])
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 610" font-family="Segoe UI, Arial, sans-serif" font-size="13" fill="#191919">',
        '<rect width="1000" height="610" fill="#ffffff"/>',
        '<text x="90" y="28" font-size="18" font-weight="600">Полные расходы за месяц, ₽</text>',
    ]
    for i, name in enumerate(names):
        x, y = 90 + (i % 3) * 290, 54 + (i // 3) * 22
        label = f"Свой сервер, {open_model}" if name == "server" else f"API: {name}"
        dash = ' stroke-dasharray="7 4"' if name == "server" else ""
        out.append(f'<line x1="{x}" x2="{x + 24}" y1="{y - 4}" y2="{y - 4}" stroke="{COLORS[i]}" stroke-width="2.5"{dash}/><text x="{x + 31}" y="{y}">{label}</text>')
    y = 0
    while y <= y_high:
        out.append(f'<line x1="{left}" x2="{left + width}" y1="{py(y):.1f}" y2="{py(y):.1f}" stroke="#e5e5e5"/><text x="{left - 8}" y="{py(y) + 4:.1f}" text-anchor="end" fill="#666666">{fmt(y)}</text>')
        y += step
    for power in range(round(math.log10(x_low)), round(math.log10(x_high)) + 1):
        out.append(f'<text x="{px(10**power):.1f}" y="{top + height + 20}" text-anchor="middle" fill="#666666">{fmt(10**power)}</text>')
    out.append(f'<text x="{left + width / 2}" y="{top + height + 44}" text-anchor="middle">Решённых задач в месяц (логарифмическая шкала)</text>')
    marks = [(need, f"ожидаемая нагрузка: {fmt(need)}")]
    if server:
        marks.append((server["capacity"], f"предел 1 сервера: {fmt(server['capacity'])}"))
    for x, label in marks:
        anchor, dx = ("end", -6) if px(x) > 600 else ("start", 6)
        out.append(f'<line x1="{px(x):.1f}" x2="{px(x):.1f}" y1="{top}" y2="{top + height}" stroke="#666666" stroke-dasharray="2 4"/><text x="{px(x) + dx:.1f}" y="{top + 14}" text-anchor="{anchor}" fill="#666666">{label}</text>')
    for i, name in enumerate(names):
        end = server["capacity"] if name == "server" else x_high
        base = fixed + (server["fixed"] if name == "server" else 0)
        rate = server["variable"] if name == "server" else api[name]
        if rate > 0:
            end = min(end, (y_high - base) / rate)
        points = [x_low * (end / x_low) ** (k / 120) for k in range(121)]
        path = " ".join(f"{px(x):.1f},{py(base + rate * x):.1f}" for x in points)
        dash = ' stroke-dasharray="7 4"' if name == "server" else ""
        out.append(f'<polyline points="{path}" fill="none" stroke="{COLORS[i]}" stroke-width="2.5"{dash}/>')
    for i, (name, x) in enumerate(crosses):
        y = fixed + api[name] * x
        out.append(f'<circle cx="{px(x):.1f}" cy="{py(y):.1f}" r="5" fill="#191919" stroke="#ffffff" stroke-width="2"/><text x="{px(x) - 10:.1f}" y="{py(y) - 12 - 18 * i:.1f}" text-anchor="end">{fmt(x)}: сервер = {name}</text>')
    if server and not crosses:
        out.append(f'<text x="{left}" y="{top + height + 72}">В пределах мощности одного сервера точек пересечения с открытой моделью и самым дешёвым API нет.</text>')
    out.append("</svg>")
    return "\n".join(out)


def report(stats: dict, econ: dict, example: tuple | None) -> tuple[str, str]:
    rate, fixed, need = econ["usd_rub"], econ["fixed_rub_month"], econ["tasks_month"]
    open_model = econ["open_model"]
    lines = ["# Результаты", "", "Файл создан командой `python checkpoint_3/analyze.py`. Не правьте его вручную.", "", "## Время и токены за полный запуск"]
    for name, s in stats.items():
        lines += ["", f"### {name}", "", f"Запусков: {s['runs']}, вызовов API: {s['calls']}, из них повторов после сбоя сети или сервера: {s['retries']}. Запусков с ошибкой: {s['errors']}, без полных данных о токенах: {s['unknown_tokens']}. Вызовов без известной стоимости: {s['unknown_cost']}.", "", "| Показатель за запуск | p50 | p90 | p95 |", "|---|---:|---:|---:|"]
        for label, values in s["quantiles"].items():
            digits = 2 if label.startswith("Время") else 0
            lines.append(f"| {label} | " + " | ".join(fmt(v, digits) for v in values or [None] * 3) + " |")
    smallest = min(s["runs"] for s in stats.values())
    lines += ["", f"Метод: линейная интерполяция, позиция (n − 1)·q. При {smallest} запусках выше p95 лежит около {smallest * 0.05:.0f} значений, поэтому p95 — ориентир, а не точная граница.", "", "## Стоимость решённой задачи", "", "| Модель | Запусков | Решено | Расходы на набор, $ | На решённую, $ | На решённую, ₽ |", "|---|---:|---:|---:|---:|---:|"]
    api = {}
    for name, s in stats.items():
        unit = s["per_solved_usd"]
        if unit is not None:
            api[name] = unit * rate
        lines.append(f"| {name} | {s['runs']} | {s['solved']} | {fmt(s['spend_usd'], 6)} | {fmt(unit, 7)} | {fmt(unit * rate if unit is not None else None, 4)} |")
    if example:
        row, tariff = example
        parts = [call_cost(c, tariff) for c in row["calls"]]
        lines += ["", f"Пример расчёта: `{row['case_id']}`, {row['model']}.", ""]
        lines += [f"- {c['step']}: {c['input_tokens']} входных и {c['output_tokens']} выходных токенов, ${p:.8f}" for c, p in zip(row["calls"], parts)]
        lines.append(f"- итого ${sum(parts):.8f} × {rate} = {fmt(sum(parts) * rate, 5)} ₽")
    lines += ["", f"## Месячный бюджет при {fmt(need)} решённых задач", "", f"Курс {rate} ₽ за $. Фиксированные платежи: {fmt(fixed)} ₽ в месяц.", "", "| Вариант | Переменные, ₽ | Всего за месяц, ₽ | Полная стоимость задачи, ₽ |", "|---|---:|---:|---:|"]
    for name, unit in api.items():
        lines.append(f"| API: {name} | {fmt(unit * need, 2)} | {fmt(unit * need + fixed, 2)} | {fmt(unit + fixed / need, 4)} |")
    server = server_model(stats[open_model], econ) if open_model in stats else None
    if server:
        total = fixed + server["fixed"] + server["variable"] * need
        lines.append(f"| Свой сервер: {open_model} | {fmt(server['variable'] * need, 2)} | {fmt(total, 2)} | {fmt(total / need, 4)} |")
        s = econ["server"]
        lines += ["", "## Собственный сервер", "", f"- Постоянные расходы: {fmt(s['purchase_rub'])} / {s['lifetime_months']} мес. + размещение {fmt(s['hosting_rub_month'])} + обслуживание {fmt(s['admin_hours_month'] * s['admin_rub_hour'])} = **{fmt(server['fixed'])} ₽ в месяц**.", f"- Время GPU на решённую задачу с учётом неудачных запусков: {fmt(server['seconds'], 3)} с.", f"- Мощность: {s['hours_day']} ч × {s['days_month']} дн. × 3600 / {fmt(server['seconds'], 3)} / пик {s['peak_factor']} = **{fmt(server['capacity'])} решённых задач в месяц**.", "", "## Когда выгоден сервер", ""]
        cheapest = min(api, key=api.get)
        for title, name in (("Та же модель по API", open_model), ("Самый дешёвый API", cheapest)):
            x = crossing(server, api[name])
            if x is None:
                text = "сервер не окупается: переменные расходы API не выше"
            elif x <= server["capacity"]:
                text = f"сервер дешевле при нагрузке от {fmt(x)} до {fmt(server['capacity'])} задач в месяц"
            else:
                text = f"в пределах мощности экономии нет: нужно {fmt(x)} задач в месяц, а сервер решит {fmt(server['capacity'])}"
            lines.append(f"- {title} ({name}): {text}.")
    lines += ["", "![Расходы за месяц](cost.svg)", ""]
    return "\n".join(lines), chart(api, server, econ, open_model) if api else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    args = parser.parse_args()
    econ = json.loads((ROOT / "economics.json").read_text(encoding="utf-8"))
    gold = load_gold()
    logs = {}
    for path in sorted(args.results.glob("*.jsonl")):
        rows = read_jsonl(path)
        if rows:
            logs[rows[0]["model"]] = rows
    if not logs:
        raise SystemExit("Журналов нет. Сначала запустите run.py")
    cases = {name: {r["case_id"] for r in rows} for name, rows in logs.items()}
    if any(len(c) != len(logs[n]) for n, c in cases.items()) or len(set(map(frozenset, cases.values()))) > 1:
        raise SystemExit("Наборы примеров у моделей различаются. Допрогоните недостающие: " + str({n: len(c) for n, c in cases.items()}))
    tariffs = econ["tariffs_usd_per_million"]
    stats = {name: summarize(rows, gold, tariffs.get(name)) for name, rows in logs.items()}
    example = next(
        ((r, tariffs.get(n)) for n, rows in logs.items() for r in rows if len(r["calls"]) == 2 and solved(r, gold) and all(call_cost(c, tariffs.get(n)) is not None for c in r["calls"])),
        None,
    )
    text, svg = report(stats, econ, example)
    (args.results / "report.md").write_text(text, encoding="utf-8", newline="\n")
    if svg:
        (args.results / "cost.svg").write_text(svg, encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
