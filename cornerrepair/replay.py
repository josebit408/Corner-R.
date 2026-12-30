"""Replay the recorded physical grid. No solver, downloads or writable state."""
import csv
import json
import math
from collections import Counter
from statistics import median

from . import grid
from .common import DATA, LIMITS, digest, need
from .decks import ANCHORS, POINTS, SUITES, TOPS, job


def records():
    """Read the ten unique measurements per (topology, process, VDD, T)."""
    jobs = {}
    for top in TOPS:
        with (DATA / f"{top}.jsonl").open(encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                q = tuple(row["point"])
                k, i, p = row["kind"], row["input_index"], row["profile"]
                key = job(top, q, k, i, p)
                need(q in POINTS and (k, i, p) in SUITES and key not in jobs, key)
                prior = q in ANCHORS and k in ("DC", "AC")
                need(row["origin"] == ("reused" if prior else "new"), key)
                need(math.isfinite(row["seconds"]) and row["seconds"] > 0, key)
                jobs[key] = row
    need(len(jobs) == len(TOPS) * len(POINTS) * len(SUITES), "Incomplete measurement table")
    return jobs


def check_values(top, point, kind, i, value, dc):
    """Cross-check the reported summaries before the two-profile decision."""
    op = value if kind == "DC" else value["op"]
    need(abs(op["vdd_v"] - point[1]) < 1e-7, "Supply mismatch")
    need(abs(op["vin_v"] - LIMITS["inputs"][top][i]) < 1e-7, "Input mismatch")
    if kind == "AC":
        c = value["crossings"]
        need(len(c) == 1 and c[0]["direction"] == "falling", "Ambiguous crossing")
        for name, limit in (("gain_db", "gain_db_min"), ("ugf_hz", "ugf_hz_min"),
                            ("pm_deg", "estimated_pm_deg_min")):
            failed = value["ac"][name] < LIMITS["ac_targets"][limit]
            need(failed == (name in value["violations"]), f"AC flag mismatch for {name}")
    if kind == "STEP":
        need(set(value["edges"]) == {"rise", "fall"}, "Missing edge")
        for edge in value["edges"].values():
            need(all(edge["checks"].values()) and edge["status"] == "PASS", "Edge failed")
            need(0 <= edge["settling_time_s"] <= 500e-9, "Settling time out of bounds")
            need(0 <= edge["overshoot_percent"] <= 10, "Overshoot out of bounds")
            need(abs(edge["step_gain"] - 1) <= .02, "Step gain out of bounds")
            need(abs(edge["endpoint_tracking_error_v"]) <= .001, "Tracking error")
            need(edge["tail_peak_to_peak_v"] <= 50e-6, "Excess tail ripple")
            need(edge["tail_half_drift_v"] <= 25e-6, "Excess tail drift")
        need(all(v["max_dc_discrepancy_v"] <= 20e-6 and v["agreement_pass"]
                 for v in value["dc_tail_agreement"].values()), "DC plateau mismatch")
        need(all(grid.same(dc[0, p], op) for p in grid.PROFILES), "Initial state mismatch")


def replay():
    """Rebuild point verdicts from measurements and compare with the fixed CSV."""
    meta = json.loads((DATA / "provenance.json").read_text())
    for name in ("points.csv", "single.jsonl", "miller.jsonl"):
        need(digest(DATA / name) == meta["tables_sha256"][name], f"Changed data file {name}")
    jobs = records()
    seen = set()

    def fetch(top, point, kind, i, profile, raw):
        key = job(top, point, kind, i, profile)
        need(key not in seen, f"Repeat measurement {key}")
        seen.add(key)
        v = jobs[key]["value"]
        check_values(top, point, kind, i, v, raw)
        if kind == "AC":
            need(grid.same(raw[i, profile], v["op"]), "AC bias mismatch")
        return v

    table = {}
    with (DATA / "points.csv").open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            point = (row["process"], float(row["VDD_V"]), int(row["temperature_C"]))
            key = (row["topology"], point)
            need(key not in table, "Duplicate point in points.csv")
            table[key] = row
    results = {}
    for top in TOPS:
        rows = []
        for q in POINTS:
            row = grid.decision(top, q, fetch)
            ref = table.pop((top, q))
            for field in ("status", "stop", "count"):
                need(str(row[field]) == ref[field], f"{top} {q} {field}")
            need(int(ref["reused"]) == (8 if q in ANCHORS else 0), "Reuse mismatch")
            for field in ref:
                if field.startswith(("min_", "max_")):
                    need(math.isclose(row[field], float(ref[field]), rel_tol=1e-10,
                                      abs_tol=1e-12), f"{top} {q} {field}")
            rows.append(row)
        need(grid.verdict(rows) == "PASS", f"Unexpected grid result for {top}")
        results[top] = rows

    need(not table and len(seen) == len(jobs), "Unexpected unused records")
    new = [r for r in jobs.values() if r["origin"] == "new"]
    need(Counter(r["kind"] for r in new) == {"AC": 328, "DC": 328, "STEP": 180},
         "Unexpected job mix")
    total = math.fsum(r["seconds"] for r in new)
    need(math.isclose(total, meta["new_solver_seconds"]), "Solver duration mismatch")
    return results, new, meta


def show():
    results, new, meta = replay()
    print("CornerRepair  |  Recorded schematic controls  |  Offline replay")
    for t, rows in results.items():
        worst = min(rows, key=lambda r: r["min_UGF_MHz"])
        proc, supply, temp = worst["point"]
        print(f'{t:8}  PASS {len(rows)}/45   min UGF {worst["min_UGF_MHz"]:.3f} MHz'
              f" at {proc.upper()} {supply:.2f} V {temp} C")
    print(f"{len(new)} new + {900-len(new)} reused = 900 measurements")
    for kind in ("DC", "AC", "STEP"):
        ts = [r["seconds"] for r in new if r["kind"] == kind]
        share = sum(ts) / meta["new_solver_seconds"]
        print(f"{kind:4}  {len(ts)} new   median {median(ts):5.2f} s   solver share {share:5.1%}")
    print(f'Original session {meta["session_seconds"]/3600:.3f} hours. No new launches.')
    print("No initially failing controls. Repair recovery is undefined.")
