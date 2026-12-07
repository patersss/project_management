"""Прогноз срока фазы 5 по числу задач и доступным часам."""

import argparse
import csv
from collections import Counter
from math import isfinite
from pathlib import Path
from random import Random
from statistics import mean, median

DATA = Path(__file__).resolve().parent


def rows(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream, delimiter=";", strict=True)


def inputs():
    estimates = []
    for row in rows("estimates.csv"):
        points = []
        for member in ("leonid", "dmitry", "andrey"):
            triple = tuple(map(float, row[member].split()))
            if len(triple) != 3 or not 0 < triple[0] <= triple[1] <= triple[2] < float("inf"):
                raise ValueError(f"{row['id']}: неверная оценка {member}")
            points.append(triple)
        estimates.append(tuple(map(median, zip(*points))))
    history = list(rows("history.csv"))
    counts = [int(row["tasks"]) for row in history]
    hours = [float(row["hours"]) for row in history]
    if not estimates or any(x < 0 or not isfinite(x) for x in counts + hours):
        raise ValueError("Проверьте оценки и недельные итоги")
    return estimates, counts, hours


def duration(remaining, history, rng):
    if not any(history):
        raise ValueError("Нет недель с положительной выработкой")
    weeks = 0
    while remaining > 0:
        remaining -= rng.choice(history)
        weeks += 1
    return weeks


def simulate(estimates, counts, hours, runs, seed):
    by_count, by_hours = Counter(), Counter()
    tasks_rng, hours_rng = Random(seed), Random(seed + 1)
    for _ in range(runs):
        by_count[duration(len(estimates), counts, tasks_rng)] += 1
        effort = sum(hours_rng.triangular(low, high, mode) for low, mode, high in estimates)
        by_hours[duration(effort, hours, hours_rng)] += 1
    return by_count, by_hours


def percentile(results, level):
    cumulative = 0
    for week in sorted(results):
        cumulative += results[week]
        if cumulative * 100 >= level * results.total():
            return week


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("Необходимо хотя бы одно испытание")
    estimates, counts, hours = inputs()
    print(f"Задач: {len(estimates)}, средние трудозатраты: {sum(map(mean, estimates)):.2f} чел.-ч")
    print(f"За {len(counts)} нед.: {sum(counts)} задач, {sum(hours):.2f} чел.-ч")
    results = simulate(estimates, counts, hours, args.runs, args.seed)
    for label, sample in zip(("По задачам", "По часам"), results):
        print(label, *(f"P{p} = {percentile(sample, p)} нед." for p in (50, 80, 90)))
    print("Неделя | По задачам | По часам")
    for week in range(1, max(map(max, results)) + 1):
        rates = [sum(n for w, n in sample.items() if w <= week) / args.runs for sample in results]
        print(f"{week:6} | {rates[0]:10.2%} | {rates[1]:8.2%}")


if __name__ == "__main__":
    main()
