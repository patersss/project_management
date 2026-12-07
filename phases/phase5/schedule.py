"""Календарный план MVP. Время в рабочих днях, интервалы [начало, конец)."""
import csv
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from graphlib import TopologicalSorter
from math import ceil
from pathlib import Path
from random import Random

ROOT = Path(__file__).parent
START = date(2027, 1, 11)
LIMIT = (2, 1, 1)
SHIFT = (8, 4, 4)


def day(n):
    return START + timedelta(days=n + 2 * (n // 5))


@dataclass
class Job:
    name: str
    source: str
    hours: tuple
    before: list

    @property
    def demand(self):
        return tuple(int(h > 0) for h in self.hours)

    @property
    def days(self):
        return max(ceil(h / s) for h, s in zip(self.hours, SHIFT))


def rows(path):
    with path.open(encoding="utf-8-sig") as f:
        yield from csv.DictReader(f, delimiter=";")


jobs = {}
total = Counter()
for row in rows(ROOT / "tasks.csv"):
    i = row["id"]
    hours = tuple(int(row[k]) for k in ("dev_h", "qa_h", "design_h"))
    if i in jobs or min(hours) < 0 or not sum(hours):
        raise ValueError(i)
    jobs[i] = Job(row["task"], row["source"], hours, row["after"].split())
    total[row["source"]] += sum(hours)
base = {r["uc"]: int(r["baseline"]) for r in rows(ROOT.parent / "phase3/expert-estimates.csv")}
if dict(total) != base:
    raise ValueError("Часы по сценариям расходятся с фазой 3")

order = list(TopologicalSorter({i: t.before for i, t in jobs.items()}).static_order())
succ = {i: [j for j, t in jobs.items() if i in t.before] for i in jobs}
d = {i: t.days for i, t in jobs.items()}
need = {i: t.demand for i, t in jobs.items()}
es, ef, ls, lf, free = {}, {}, {}, {}, {}
for i in order:
    es[i] = max((ef[j] for j in jobs[i].before), default=0)
    ef[i] = es[i] + d[i]
critical = max(ef.values())
for i in reversed(order):
    lf[i] = min((ls[j] for j in succ[i]), default=critical)
    ls[i] = lf[i] - d[i]
    free[i] = min((es[j] for j in succ[i]), default=critical) - ef[i]

# Меньший ключ даёт больший приоритет.
rules = {name: {} for name in "SLK FREE LST LFT LSTLFT GRPW LPT MIS GRD GRWC GCRWC ROT".split()}
for i in jobs:
    group = [i] + succ[i]
    r = sum(need[i])
    scores = (ls[i] - es[i], free[i], ls[i], lf[i], ls[i] + lf[i],
              -sum(d[j] for j in group), -d[i], -len(succ[i]), -d[i] * r,
              -r, -sum(sum(need[j]) for j in group),
              -sum(a / b for a, b in zip(need[i], LIMIT)) / d[i])
    for rule, score in zip(rules.values(), scores):
        rule[i] = score


def build(keys):
    """Последовательно вставляем работу в первое свободное окно."""
    load = [[0] * sum(d.values()) for _ in LIMIT]
    finish = {}
    pending = sorted(jobs, key=lambda i: (keys[i], i))
    while pending:
        i = next(j for j in pending if all(k in finish for k in jobs[j].before))
        pending.remove(i)
        start = max((finish[j] for j in jobs[i].before), default=0)
        while True:
            conflict = next((k for a, cap, line in zip(need[i], LIMIT, load) if a
                             for k in range(start, start + d[i]) if line[k] + a > cap), None)
            if conflict is None:
                break
            start = conflict + 1
        finish[i] = start + d[i]
        for line, a in zip(load, need[i]):
            for k in range(start, finish[i]):
                line[k] += a
    return finish


def verify(plan):
    if plan.keys() != jobs.keys():
        raise ValueError("Неполный план")
    events = Counter()
    for i, end in plan.items():
        start = end - d[i]
        if start < 0 or any(plan[j] > start for j in jobs[i].before):
            raise ValueError(f"Нарушена зависимость для {i}")
        for role, n in enumerate(need[i]):
            events[start, role] += n
            events[end, role] -= n
    busy = [0] * len(LIMIT)
    for k, role in sorted(events):
        busy[role] += events[k, role]
        if busy[role] > LIMIT[role]:
            raise ValueError(f"Перегрузка в день {k + 1}")


def solve():
    rng = Random(42)
    results = {}
    best = None
    for name, keys in list(rules.items()) + [
        (f"R{n}", {i: rng.random() for i in jobs}) for n in range(1, 1001)
    ]:
        plan = build(keys)
        verify(plan)
        results[name] = max(plan.values())
        if best is None or results[name] < results[best]:
            best, selected = name, plan
    return results, best, selected


if __name__ == "__main__":
    results, best, plan = solve()
    print("Без ограничений:", critical)
    print({name: results[name] for name in rules})
    samples = list(results.values())[len(rules):]
    print("Случайные порядки:", min(samples), sum(samples) / len(samples), max(samples))
    print(best, results[best], "раб. дн.", START, day(results[best] - 1))
    for i, t in jobs.items():
        print(i, day(plan[i] - d[i]), day(plan[i] - 1), t.name)
