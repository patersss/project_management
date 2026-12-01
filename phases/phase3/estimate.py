"""Пересчёт COSMIC, Use Case Points и сценарной оценки трудозатрат."""

import argparse
import csv
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path


DATA = Path(__file__).resolve().parent
MOVEMENTS = ("E", "X", "R", "W")
SCENARIOS = ("low", "baseline", "high")
ACTOR_WEIGHT = {"Гость": 3, "Участник": 3, "Администратор": 3, "Планировщик": 1}


def read_rows(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream, delimiter=";", strict=True)


def split_items(value):
    if not value:
        return []
    items = [item.strip() for item in value.split("|")]
    if "" in items or len(items) != len(set(items)):
        raise ValueError(f"Пустой или повторный элемент: {value}")
    return items


def case_weight(transactions):
    if transactions <= 3:
        return 5
    if transactions <= 7:
        return 10
    return 15


def read_keyed_rows(name, key):
    rows = {}
    for row in read_rows(name):
        code = row[key]
        if not code or code in rows:
            raise ValueError(f"{name}: пустой или повторный ключ {code!r}")
        rows[code] = row
    return rows


def read_factors():
    factors = read_keyed_rows("ucp-factors.csv", "id")
    technical = {f"T{index}" for index in range(1, 14)}
    environmental = {f"E{index}" for index in range(1, 9)}
    if factors.keys() != technical | environmental:
        raise ValueError("Ожидаются факторы T1–T13 и E1–E8")
    weighted = {}
    for code, row in factors.items():
        rating = int(row["rating"])
        weight = Decimal(row["weight"])
        if not 0 <= rating <= 5 or not weight.is_finite():
            raise ValueError(f"{code}: вес должен быть числом, балл от 0 до 5")
        weighted[code] = weight * rating
    return sum(weighted[code] for code in technical), sum(weighted[code] for code in environmental)


def calculate(excluded, hours_per_point):
    ucp_rows = read_keyed_rows("ucp.csv", "uc")
    model_rows = read_keyed_rows("expert-estimates.csv", "uc")
    processes = {code: {} for code in ucp_rows}
    for row in read_rows("cosmic.csv"):
        code, name = row["uc"], row["process"]
        if code not in processes or not name or name in processes[code]:
            raise ValueError(f"cosmic.csv: неверный или повторный процесс {code} / {name}")
        counts = {kind: len(split_items(row[kind])) for kind in MOVEMENTS}
        if not counts["E"] or not (counts["W"] or counts["X"]):
            raise ValueError(f"{code} / {name}: процесс должен содержать E и хотя бы один X или W")
        processes[code][name] = counts
    if model_rows.keys() != ucp_rows.keys() | {"COMMON"} or not all(processes.values()):
        raise ValueError("Коды сценариев в расчётах расходятся или не указан общий блок COMMON")

    unknown = excluded - ucp_rows.keys()
    if unknown:
        raise ValueError(f"Нет таких сценариев: {', '.join(sorted(unknown))}")
    active = [code for code in ucp_rows if code not in excluded]
    if not active:
        raise ValueError("Для расчёта нужен хотя бы один сценарий")

    model = {}
    for code, row in model_rows.items():
        low, baseline, high = (int(row[key]) for key in SCENARIOS)
        if not 0 < low <= baseline <= high:
            raise ValueError(f"{code}: ожидается 0 < low <= baseline <= high")
        model[code] = dict(zip(SCENARIOS, (low, baseline, high)))

    cases = {}
    actors = set()
    for code in active:
        movements = {
            kind: sum(counts[kind] for counts in processes[code].values())
            for kind in MOVEMENTS
        }
        transactions = len(split_items(ucp_rows[code]["transactions"]))
        case_actors = set(split_items(ucp_rows[code]["actors"]))
        if not transactions or not case_actors or case_actors - ACTOR_WEIGHT.keys():
            raise ValueError(f"{code}: нужны транзакции и акторы из реестра")
        actors.update(case_actors)
        cases[code] = {
            "cosmic": movements | {"total": sum(movements.values())},
            "transactions": transactions,
            "ucw": case_weight(transactions),
            "model": model[code],
        }

    cosmic = {kind: sum(case["cosmic"][kind] for case in cases.values()) for kind in MOVEMENTS}
    uaw = sum(ACTOR_WEIGHT[actor] for actor in actors)
    uucw = sum(case["ucw"] for case in cases.values())
    tfactor, efactor = read_factors()
    tcf = Decimal("0.6") + Decimal("0.01") * tfactor
    ecf = Decimal("1.4") - Decimal("0.03") * efactor
    points = (uaw + uucw) * tcf * ecf
    totals = {key: sum(model[code][key] for code in [*active, "COMMON"]) for key in SCENARIOS}
    return {
        "cases": cases,
        "cosmic": cosmic | {"total": sum(cosmic.values())},
        "ucp": {
            "uaw": uaw, "uucw": uucw, "uucp": uaw + uucw,
            "tfactor": float(tfactor), "efactor": float(efactor),
            "tcf": float(tcf), "ecf": float(ecf),
            "points": float(points), "rate": float(hours_per_point),
            "hours": float(points * hours_per_point),
        },
        "common": model["COMMON"],
        "model": totals,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exclude", nargs="+", default=[], metavar="UC", help="сценарии для исключения")
    parser.add_argument("--hours-per-point", default="20", help="чел.-ч на UCP")
    parser.add_argument("--json", action="store_true", help="вывод для автоматической обработки")
    args = parser.parse_args()
    try:
        rate = Decimal(args.hours_per_point)
    except InvalidOperation:
        parser.error("--hours-per-point должен быть конечным положительным числом")
    if not rate.is_finite() or rate <= 0:
        parser.error("--hours-per-point должен быть конечным положительным числом")
    try:
        result = calculate(set(args.exclude), rate)
    except (OSError, KeyError, TypeError, ValueError, InvalidOperation, csv.Error) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print("Сценарий | CFP | Транзакции | Вес UCP | Базовая модель, чел.-ч")
    for code, case in result["cases"].items():
        print(f"{code} | {case['cosmic']['total']} | {case['transactions']} | "
              f"{case['ucw']} | {case['model']['baseline']}")
    cosmic, ucp, model = result["cosmic"], result["ucp"], result["model"]
    counts = ", ".join(f"{kind}={cosmic[kind]}" for kind in MOVEMENTS)
    print(f"COSMIC: {cosmic['total']} CFP ({counts})")
    print(f"UCP: ({ucp['uaw']} + {ucp['uucw']}) × {ucp['tcf']:.3f} × {ucp['ecf']:.3f}"
          f" = {ucp['points']:.3f} UCP = {ucp['hours']:.2f} чел.-ч при {ucp['rate']:g} чел.-ч/UCP")
    print(f"Сценарная модель с общими работами: {model['baseline']} чел.-ч "
          f"(нижняя и верхняя границы: {model['low']}–{model['high']} чел.-ч)")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
