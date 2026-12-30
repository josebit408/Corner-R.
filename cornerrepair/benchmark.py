"""Public replay of the H1 comparison, radius follow-up and A1 short screen.

The policy only sees responses to its own requests. An absent job is an error.
No recovery can be inferred by the screen. No command here launches ngspice.
"""
from collections import Counter
import csv
import io
import json
import math

from . import ac, decks, grid, radius, replay, study
from .common import DATA, need, once
from .ordering import table

REPAIR = DATA / "repair"
A1 = DATA / "a1"
H1_PLAN = json.loads((REPAIR / "h1.json").read_text(encoding="utf-8"))
PLAN = json.loads((A1 / "plan.json").read_text(encoding="utf-8"))
H1_STARTS = {r["id"]: (r["load_fF"], (r["input_units_per_side"], r["X7_units"]))
             for r in H1_PLAN["starts"]}
A1_STARTS = {f"A{i:02d}{tag}": (load, tuple(x))
             for i, x in enumerate(PLAN["units"], 1)
             for tag, load in zip(("L", "H"), PLAN["loads_fF"])}
ALL_STARTS = {**H1_STARTS, **A1_STARTS}
PREFIX = study.schedule("single")[:3]
METHODS = radius.METHODS
FIXED = {"fixed_joint": (1, -1), "fixed_input": (1, 0)}
KEYS = ["start", "load_fF", "method", "initial", "final", "recovered", "jump",
        "endpoint_u", "endpoint_v", "logical_calls", "logical_DC", "logical_AC",
        "logical_STEP", "reason"]


def make_deck(load, x, q, kind, i, profile, library):
    """Use the same physical-bias template and load substitution as H1 and A1."""
    need(load in {ff for ff, _ in ALL_STARTS.values()}, "Unknown load")
    base = decks.generate("single", q, kind, i, profile, library)
    netlist = study.render(base, "single", x)
    return once(netlist, "\nCL out 0 2.5p\n", f"\nCL out 0 {load / 1000:g}p\n")


def physical(load, x, q, kind, i, profile):
    return study.identity((f"L{load}", "single", ()), x, q, kind, i, profile)


def records(path):
    rows = {}
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            r = json.loads(line)
            need(r["key"] not in rows and math.isfinite(r["seconds"]) and r["seconds"] > 0,
                 f"Bad job in {path.name}")
            rows[r["key"]] = r
    return rows


class Lookup:
    """A simulator callback with private request accounting for one policy and start."""
    def __init__(self, jobs, load):
        self.jobs = jobs
        self.load = load
        self.keys = []
        self.used = set()

    def __call__(self, case, x, q, kind, i, profile, dc, method, phase):
        key = physical(self.load, x, q, kind, i, profile)
        need(key in self.jobs, "Missing measurement " + key)
        need(key not in self.used, "Repeated charge " + key)
        self.keys.append(key)
        self.used.add(key)
        value = self.jobs[key]["value"]
        replay.check_values("single", q, kind, i, value, dc)
        if kind == "AC":
            need(grid.same(dc[i, profile], value["op"]), "AC bias changed " + key)
        return value


class Fixed(study.Arm):
    """Original H1 rule for an isolated bandwidth failure at the hot first input."""
    def select(self, x, witness):
        if witness["block"] != "AC0" or tuple(witness["witness"]) != study.H:
            return None, "outside rule"
        pair = ac.pair(*(self.cache[study.identity(self.case, x, study.H, "AC", 0, p)]
                         for p in decks.PROFILES))
        if pair["status"] != "FAIL" or pair["violations"] != ["ugf_hz"]:
            return None, "outside rule"
        y = tuple(a + b for a, b in zip(x, FIXED[self.method]))
        return (y, "fixed step") if study.legal("single", y) else (None, "at bound")


def holdout(jobs):
    """Check the planned, two-move study using only its own observations."""
    paths = {}
    planned = {(r["start"], r["method"]): r for r in table(REPAIR / "by_start.csv")}
    outcomes = []
    all_jobs = set()
    for summary_row in table(REPAIR / "methods.csv"):
        method = summary_row["method"]
        cls = Fixed if method in FIXED else study.Arm
        calls = recovered = failures = 0
        method_jobs = set()
        for name, (load, start) in H1_STARTS.items():
            fetch = Lookup(jobs, load)
            decision = cls((name, "single", start), method, fetch).run()
            expected = planned.pop((name, method))
            need(decision["initial"] == expected["initial"] and decision["final"] == expected["final"]
                 and str(decision["recovered"]) == expected["recovered"]
                 and tuple(decision["code"]) == (int(expected["last_input"]), int(expected["last_X7"]))
                 and decision["calls"] == len(fetch.keys) == int(expected["calls"]),
                 f"H1 decision changed for {name}, {method}")
            if decision["final"] == "PASS":
                need(decision["path"][-1]["all_pass"] == 45, "Incomplete endpoint")
            if method == "maximin":
                paths[name] = fetch.keys
            method_jobs.update(fetch.used)
            calls += len(fetch.keys)
            recovered += int(decision["recovered"])
            failures += int(decision["initial"] == "FAIL")
        need((calls, recovered, failures, len(method_jobs)) ==
             tuple(int(summary_row[key]) for key in ("logical_calls", "recovered", "initial_fail",
                                                      "distinct_job_keys")), "H1 summary")
        outcomes.append((method, recovered, failures, calls))
        all_jobs.update(method_jobs)
    need(not planned and all_jobs == set(jobs) and len(jobs) == 3024, "H1 job coverage")
    return outcomes, paths


def as_csv(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def evaluate_one(case, load, method, fetch):
    charges = []

    def request(label, x, q, k, i, p, dc, _, phase):
        need(label == case, "Start identity")
        charges.append((phase, physical(load, x, q, k, i, p), k))
        return fetch(label, x, q, k, i, p, dc, method, phase)

    decision = radius.decide(case, method, request)
    need(len(charges) == decision["logical_calls"] <= radius.LIMIT, "Logical cost")
    decision.update(load_fF=load, charges=charges)
    return decision


def summary(arms):
    need(len(arms)%len(METHODS)==0 and len({(a['start'],a['method']) for a in arms})==len(arms),
         'Partial or duplicate rows')
    for start in {a['start'] for a in arms}:
        by=[a for a in arms if a['start']==start]
        need({a['method'] for a in by}==set(METHODS)
             and all(a['attempts'][0]==by[0]['attempts'][0] for a in by),'Initial decision disagreement')
    total=[]
    for method in METHODS:
        current=[a for a in arms if a['method']==method]
        outcomes=Counter(a['initial'] for a in current)
        end=[a for a in current if a['recovered']]
        distinct={(d['load_fF'],*d['endpoint']) for d in end}
        calls=sum(a['logical_calls'] for a in current)
        types=Counter(k for d in current for _,_,k in d['charges'])
        passes=sum(d['final']=='PASS' for d in current)
        total.append(dict(method=method,starts=len(current),initial_pass=outcomes['PASS'],
            initial_fail=outcomes['FAIL'],initial_unverified=outcomes['UNVERIFIED'],
            recovered=len(end),final_pass=passes,distinct_repairs=len(distinct),
            unresolved=sum(d['initial']=='FAIL' and d['final']=='UNVERIFIED' for d in current),
            logical_calls=calls,logical_DC=types['DC'],logical_AC=types['AC'],logical_STEP=types['STEP'],
            outside_final_pass_grids=calls-450*passes,
            distinct_keys=len({key for d in current for _,key,k in d['charges']})))
    return total

def tables(arms):
    by, trials, models = [], [], []
    for d in arms:
        common={k:d[k] for k in ('start','load_fF','method')}
        counts=Counter(k for _,_,k in d['charges'])
        u,v0=d['endpoint'] or ('','')
        row=dict(d,endpoint_u=u,endpoint_v=v0,**{'logical_'+k:counts[k] for k in ['DC','AC','STEP']})
        by.append({k:row[k] for k in KEYS})
        for trial in d['attempts']:
            trials.append(dict(**common,**{k:trial.get(k,'') for k in
                ['phase','code','radius','calls','total','status','point','block','passed_points']}))
        model=d['model']
        if d['method']=='adaptive' and model:
            for j,p in model['shells'].items():
                models.append(dict(start=d['start'],load_fF=d['load_fF'],hard=model['hard'],
                    guarded=model['guarded'],jump=d['jump'],radius=j,code=p['code'],
                    guard_slack=round(p['guard_slack'],9),hard_slack=round(p['hard_slack'],9)))
    out={'summary':summary(arms),'decisions':by,'trials':trials,'model':models}
    out['by_load']=[dict(load_fF=f,**d) for f in sorted({a['load_fF'] for a in arms})
                    for d in summary([a for a in arms if a['load_fF']==f])]
    return {k+'.csv':as_csv(vv) if vv else '' for k,vv in out.items()}

def costs(arms,seconds):
    """Attach timing only after every decision. Retain both logical and shared-key costs."""
    totals=[]
    for row in summary(arms):
        m=row['method']
        keys=[k for a in arms if a['method']==m for _,k,_ in a['charges']]
        need(all(seconds[k]>0 and math.isfinite(seconds[k]) for k in keys),'Invalid solver time')
        totals.append(dict(method=m,logical_calls=len(keys),
            charged_solver_s=round(math.fsum(seconds[k] for k in keys),6),
            distinct_keys=len(set(keys)),
            distinct_solver_s=round(math.fsum(seconds[k] for k in sorted(set(keys))),6)))
    pairs=[]
    for start in sorted({a['start'] for a in arms}):
        group={a['method']:a for a in arms if a['start']==start}
        a,b=group['adaptive'],group['cap4']
        diff=lambda typ:sum(t==typ for _,k,t in b['charges'])-sum(t==typ for _,k,t in a['charges'])
        pairs.append(dict(start=start,load_fF=b['load_fF'],initial=b['initial'],
            adaptive_jump=a['jump'],cap4_final=b['final'],adaptive_final=a['final'],
            recovery_delta=int(a['recovered'])-int(b['recovered']),
            cap4_calls=b['logical_calls'],adaptive_calls=a['logical_calls'],
            calls_saved=b['logical_calls']-a['logical_calls'],DC_saved=diff('DC'),AC_saved=diff('AC'),
            STEP_saved=diff('STEP'),charged_solver_s_saved=round(
                math.fsum(seconds[k] for _,k,_ in b['charges'])-
                math.fsum(seconds[k] for _,k,_ in a['charges']),6)))
    return {'paired.csv':as_csv(pairs),'costs.csv':as_csv(totals)}


def followup(jobs, original):
    """Same starts, separate development replay, with only the measured additional grid."""
    need(list(METHODS) == PLAN["methods"] and radius.LIMIT == PLAN["logical_calls_per_arm"],
         "Policy list or budget changed")
    decisions = []
    for name, (load, start) in H1_STARTS.items():
        for method in METHODS:
            fetch = Lookup(jobs, load)
            d = evaluate_one((name, "single", start), load, method, fetch)
            if method == "cap2":
                need(fetch.keys == original[name], "H1 maximin trajectory changed")
            decisions.append(d)
    need(len({k for arm in decisions for _, k, _ in arm["charges"]}) == 2574, "Radius job coverage")
    files = {**tables(decisions), **costs(decisions, {k: d["seconds"] for k, d in jobs.items()})}
    for name, actual in files.items():
        need(actual == (REPAIR / name).read_text(encoding="utf-8"), "Replay changed " + name)
    return summary(decisions)


def short_screen(name, fetch):
    """Stop at the first failed or disputed point. A clean prefix can only be pending."""
    load, start = A1_STARTS[name]
    arm = study.Arm((name, "single", start), "prefix", fetch)
    panel = []
    for point in PREFIX:
        entry = arm.static(start, point)
        panel.append(entry)
        if entry["status"] != "PASS":
            break
    last = panel[-1]
    status = "PENDING_GRID" if last["status"] == "PASS" else last["status"]
    return status, panel


def confirm_screen():
    jobs = records(A1 / "measurements.jsonl")
    expected = {r["start"]: r for r in table(A1 / "screen.csv")}
    need(tuple(map(tuple, PLAN["screen"])) == PREFIX, "Screen changed")
    used = set()
    results = {}
    for name, (load, start) in A1_STARTS.items():
        fetch = Lookup(jobs, load)
        status, panel = short_screen(name, fetch)
        mins = [pair["minimum"] for block in panel for pair in block["ac"]]
        actual = {
            "min_observed_ugf_mhz": min(d["ugf_hz"] for d in mins) / 1e6,
            "min_observed_pm_deg": min(d["pm_deg"] for d in mins),
            "hot_ugf_mhz": mins[0]["ugf_hz"] / 1e6,
            "hot_pm_deg": mins[0]["pm_deg"],
            "solver_s": math.fsum(jobs[k]["seconds"] for k in fetch.used),
        }
        last = panel[-1]
        row = expected.pop(name)
        need(status == row["screen"] and tuple(map(int, (row["u"], row["v"]))) == start
             and load == int(row["load_fF"]) and len(fetch.keys) == int(row["calls"])
             and row["last_point"] == decks.slug(tuple(last["q"]))
             and ",".join(last["ac"][-1]["violations"]) == row["violations"]
             and all(math.isclose(x, float(row[k]), rel_tol=1e-12) for k, x in actual.items()),
             "A1 prefix changed " + name)
        results[name] = status
        used.update(fetch.used)
    need(used == set(jobs) and len(used) == 70 and not expected, "A1 screen coverage")
    return results


def verify():
    jobs = records(REPAIR / "h1.jsonl")
    methods, paths = holdout(jobs)
    extra = records(REPAIR / "extension.jsonl")
    need(len(extra) == 450 and not set(extra).intersection(jobs), "Extension overlap")
    return methods, followup({**jobs, **extra}, paths), confirm_screen()

