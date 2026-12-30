"""Replay the independent four-corner, ideal-reference study in acquisition order."""
import csv
import itertools
import json
import math
from collections import Counter

from .common import DATA, need
from .ranker import Ranker

ROOT = DATA / "screening"
HISTORY = tuple("HTPN")
UNIT = dict.fromkeys(HISTORY, 1)
BOUNDS = {
    "single": dict(input_w_um=(60, 100), bias_leaf_w_um=(60, 100),
                   mirror_out_w_um=(20.2, 20.6), cascode_w_um=(60, 100)),
    "miller": dict(input_w_um=(15, 25), mirror_w_um=(15, 25),
                   stage2_p_w_um=(60, 100), output_n_w_um=(30, 50)),
}


def table(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def training(rows, limit):
    """No evaluation-set labels enter the initial fit."""
    examples = []
    for row in rows:
        labels = {}
        for name, block in row["corners"].items():
            pairs = block["phase_pairs"]
            need(len(pairs) == 2 and all((a < limit) == (b < limit) for a, b in pairs),
                 "Development profiles disagree")
            good = all(min(pair) >= limit for pair in pairs) and block["base"] == "PASS"
            labels[name] = "PASS" if good else "FAIL"
            if limit == 60:
                need(labels[name] == block["base"], "Base label changed")
        examples.append((row["widths"], labels))
    return examples


def prefix(order, labels):
    """Charge all four measurements of a visited block before rejecting."""
    need(len(order) == 4 and set(order) == set(labels) == set(HISTORY), "Corner set")
    obs = []
    for corner in order:
        status = labels[corner]
        need(status in ("PASS", "FAIL"), "Unverified block")
        obs.append((corner, status))
        if status == "FAIL":
            break
    return obs


def best_static(examples):
    def cost(order):
        return sum(len(prefix(order, labels)) for _, labels in examples)
    return min(itertools.permutations(HISTORY), key=cost)


def outcomes(code):
    failed = set() if code == "PASS" else set(code)
    need(failed <= set(HISTORY), "Unknown failure code")
    return {c: "FAIL" if c in failed else "PASS" for c in HISTORY}


def confirm():
    paired = table(ROOT / "paired.csv")
    records = {r["id"]: r for r in paired}
    need(len(records) == len(paired) == 128, "Duplicate or missing pair")
    expected = table(ROOT / "policies.csv")
    totals = Counter()
    for stage, bounds in BOUNDS.items():
        batch = json.loads((ROOT / f"{stage}.json").read_text(encoding="utf-8"))
        candidates = batch["candidates"]
        need(len(batch["training"]) == len(candidates) == 64, stage)
        need([r["id"] for r in paired if r["stage"] == stage] == [c["id"] for c in candidates],
             "Changed evaluation stream")
        for limit in (65, 60):
            train = training(batch["training"], limit)
            fixed = best_static(train)
            if limit == 65:
                need("".join(fixed) == batch["fixed"], "Fixed order")
            online = Ranker(bounds, UNIT, HISTORY, train)
            frozen = Ranker(bounds, UNIT, HISTORY, train, learn=False)
            # This hindsight comparator is kept separate from both fitted models.
            posthoc = best_static([(None, outcomes(records[c["id"]][f"failed{limit}"]))
                                   for c in candidates])
            for design in candidates:
                key, params = design["id"], design["parameters"]
                row = records[key]
                need(design["first"] == row["first"], "Paired arm order")
                plans = {"ctx_online": online.begin(key, params)["order"],
                         "ctx_frozen": frozen.begin(key, params)["order"],
                         "dev_static": fixed, "history": HISTORY}
                labels = outcomes(row[f"failed{limit}"])
                plans["best_static_posthoc"] = posthoc
                plans["oracle"] = sorted(HISTORY, key=lambda c: labels[c] != "FAIL")
                for method, order in plans.items():
                    seen = prefix(order, labels)
                    result = seen[-1][1]
                    need((result == "FAIL") == ("FAIL" in labels.values()), "Decision mismatch")
                    if method == "ctx_online":
                        online.finish(key, seen)
                    elif method == "ctx_frozen":
                        frozen.finish(key, seen)
                    columns = {"ctx_online": "ctx", "dev_static": "fixed", "ctx_frozen": "frozen"}
                    if limit == 65 and method in columns:
                        col = columns[method]
                        need(result == row["decision"] and "".join(order) == row[col + "_order"]
                             and 4 * len(seen) == int(row[col + "_calls"]), key + " " + col)
                    for subset in (stage, "pooled"):
                        ix = (subset, limit, method)
                        totals[ix, "calls"] += 4 * len(seen)
                        totals[ix, "failures"] += int(result == "FAIL")
                        totals[ix, "first_reject"] += int(len(seen) == 1)
    indices = set()
    for r in expected:
        index = (r["stage"], int(r["pm"]), r["method"])
        indices.add(index)
        for field in ("calls", "failures", "first_reject"):
            need(totals[index, field] == int(r[field]), f"Ordering result changed at {index}")
    need(len(indices) == len(expected) == 36, "Missing policy rows")
    for r in paired:
        need(int(r["saved_calls"]) == int(r["fixed_calls"]) - int(r["ctx_calls"])
             and math.isclose(float(r["saved_s"]), float(r["fixed_s"]) - float(r["ctx_s"]))
             and min(float(r[k]) for k in ("fixed_s", "ctx_s")) > 0, r["id"])
    return {limit: (totals[("pooled", limit, "dev_static"), "calls"],
                    totals[("pooled", limit, "ctx_online"), "calls"]) for limit in (65, 60)}, \
        tuple(math.fsum(float(r[k]) for r in paired) for k in ("fixed_s", "ctx_s"))


def paired_timing():
    """Check matching input/profile measurements and replay the within-draw stop rule."""
    root = DATA / "timing"
    pairs = table(root / "paired_costs.csv")
    profiles = table(root / "profiles.csv")
    need(len({p["seed"] for p in pairs}) == len(pairs) == 40, "Missing timing pairs")
    need(Counter(p["corner"] for p in pairs) == {"SF": 20, "FS": 20}, "Timing corners")
    jobs = {}
    for r in profiles:
        k = (r["seed"], r["method"], r["input_V"], r["profile"])
        need(k not in jobs and r["status"] in ("PASS", "FAIL"), "Profile result")
        jobs[k] = r
    for pair in pairs:
        seed = pair["seed"]
        status = []
        for level in ("0.45", "0.46"):
            full = [jobs.pop((seed, "full", level, p)) for p in ("standard", "refined")]
            need(full[0]["status"] == full[1]["status"], "Unresolved draw")
            if "FAIL" not in status:
                for row in full:
                    early = jobs.pop((seed, "early", level, row["profile"]))
                    need(early["corner"] == row["corner"] == pair["corner"] and
                         all(early[k] == row[k] for k in ("status", "tracking_mV", "UGF_MHz",
                                                          "reference_uA")), "Repeat mismatch")
            status.append(full[0]["status"])
        verdict = "FAIL" if "FAIL" in status else "PASS"
        need(int(pair["early_calls"]) == (2 if status[0] == "FAIL" else 4)
             and int(pair["full_calls"]) == 4 and verdict == pair["verdict"]
             and pair["first_input"] == status[0] and pair["second_input"] == status[1], seed)
        need(math.isclose(float(pair["saved_s"]), float(pair["full_s"]) - float(pair["early_s"]),
                          abs_tol=1e-9), "Timing difference")
    need(not jobs, "Extra paired records")
    return tuple(math.fsum(float(p[k]) for p in pairs) for k in ("full_s", "early_s")), \
        tuple(sum(int(p[k]) for p in pairs) for k in ("full_calls", "early_calls"))
