"""Rebuild the paired recovery paths without launching a simulator.

With --raw-work, check every original job receipt and remeasure all local traces.
The default reads only sanitized tables from this repository.
"""
import argparse
import csv
import json
import math
from collections import Counter
from pathlib import Path

from . import decks, grid, replay, study
from .common import DATA, digest, need

BASE = DATA / "recovery"


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def remeasure(work, row, case, x, point, kind, index, profile, raw):
    key = row["key"]
    base = work / "jobs" / key
    receipt = base / "done.json"
    need(digest(receipt) == row["receipt_sha256"], "Different original receipt " + key)
    r = load(receipt)
    folder = base / r["attempt"]
    for name, h in r["files"].items():
        need(digest(folder / name) == h, f"{key} {name}")
    v = grid.measure(case[1], point, kind, index, profile, folder, raw)
    need(v == r["value"] == row["value"], "Changed raw measurement " + key)


def verify(raw_work=None, verbose=False):
    meta = load(BASE / "audit.json")
    cases = [case[0] for case in study.STARTS]
    for name in [c + ".jsonl" for c in cases] + ["designs.csv", "points.csv"]:
        need(digest(BASE / name) == meta["tables"][name], "Changed table " + name)
    jobs = {}
    for c in cases:
        with (BASE / (c + ".jsonl")).open(encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                k = r["key"]
                need(k.startswith(c + "_") and k not in jobs, "Unexpected job " + k)
                jobs[k] = r
    with (BASE / "designs.csv").open(encoding="utf-8", newline="") as f:
        designs = {(r["case"], r["arm"]): r for r in csv.DictReader(f)}
    with (BASE / "points.csv").open(encoding="utf-8", newline="") as f:
        points = {(r["case"], r["arm"], r["process"], float(r["vdd"]),
                   int(r["temp_C"])): r for r in csv.DictReader(f)}
    seen, counted = set(), Counter()

    def fetch(case, x, q, k, i, p, dc, method, phase):
        key = study.identity(case, x, q, k, i, p)
        row = jobs[key]
        if key not in seen:
            replay.check_values(case[1], q, k, i, row["value"], dc)
            if k == "AC":
                need(grid.same(dc[i, p], row["value"]["op"]), key)
            if raw_work is not None:
                remeasure(raw_work, row, case, x, q, k, i, p, dc)
            counted[k] += 1
            seen.add(key)
            if raw_work is not None and verbose and len(seen) % 100 == 0:
                print("Raw replay", len(seen), "/", len(jobs), flush=True)
        return row["value"]

    arms = []
    shared = {}
    for case in study.STARTS:
        name, top, start = case
        by_method = []
        for method in study.CFG["methods"]:
            arm = study.Arm(case, method, fetch).run()
            arms.append(arm)
            by_method.append(set(arm["used"]))
            ref = designs.pop((name, method))
            x = arm["code"]
            need(x == (int(ref["input_units"]), int(ref["second_units"])), name)
            need(len(arm["polls"]) == int(ref["moves"]), name)
            for field in ("initial", "final", "calls", "recovered"):
                need(str(arm[field]) == ref[field], f"{name} {method} {field}")

            def final(top, q, kind, i, p, raw):
                key = study.identity(case, x, q, kind, i, p)
                need(key in arm["used"], "Missing final job " + key)
                return jobs[key]["value"]

            rows = [grid.decision(top, q, final) for q in decks.POINTS]
            need(grid.verdict(rows) == ref["final"] == "PASS", name)
            for row in rows:
                original = points.pop((name, method, *row["point"]))
                need(original["status"] == row["status"], name)
                for field in original:
                    if field.startswith(("min_", "max_")):
                        need(math.isclose(row[field], float(original[field]), abs_tol=1e-12), field)
            for field in ref:
                if field.startswith(("min_", "max_")):
                    reduce = min if field.startswith("min_") else max
                    need(math.isclose(reduce(r[field] for r in rows), float(ref[field])), field)
            n = sum(r["min_UGF_MHz"] >= 10.5 and r["min_est_PM_deg"] >= 65 for r in rows)
            need(n == int(ref["points_10p5MHz_65deg"]), name)
            if verbose:
                print(name, method, start, "->", x, arm["initial"], "->", arm["final"],
                      arm["calls"], "calls | soft targets", n, "/45", flush=True)
        shared[name] = len(set.intersection(*by_method))

    need(not points and not designs and set(jobs) == seen, "Incomplete replay")
    need(len(jobs) == meta["jobs"] and shared == meta["shared_by_case"], "Work accounting")
    need(dict(counted) == meta["job_types"] and study.outcomes(arms) == meta["outcomes"],
         "Inconsistent method summary")
    need(math.isclose(math.fsum(r["seconds"] for r in jobs.values()), meta["solver_seconds"]),
         "Inconsistent solver timing")
    return dict(status="PASS", decisions=len(arms), unique_jobs=len(seen),
                shared=sum(shared.values()), outcomes=study.outcomes(arms),
                original_jobs_remeasured=len(seen) if raw_work is not None else 0,
                raw_traces_remeasured=counted["AC"] + counted["STEP"] if raw_work is not None else 0,
                simulator_launches=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-work", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.raw_work, verbose=True), indent=2))
