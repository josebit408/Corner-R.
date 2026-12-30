"""PVT grid and witness-first decisions for a single condition."""
from . import dc, ac, step
from . import transient as metrics
from .common import LIMITS, need
from .decks import PROFILES, PROBES, POINTS, TOPS, job, slug, monitors


def same(ref, v):
    return all((abs(v[k] - x) <= (1e-05 if k.endswith('_v') else max(1e-12, 0.001 * abs(x))) for k, x in ref.items()))


def measure(t, q, kind, j, p, folder, rawdc):
    """Check one solver result against the relevant DC measurements."""
    fields = monitors(t)
    log = (folder / 'solver.log').read_text(errors='replace')
    need('ngspice-45.2 done' in log, 'solver did not finish')
    if kind == 'AC':
        return ac.acresult(p, log, (folder / 'response.dat').read_text(), rawdc[j, p])
    v = ac.scalars(log, 'cr_', fields)
    need(abs(v['vdd_v'] - q[1]) < 1e-07 and abs(v['vin_v'] - LIMITS['inputs'][t][j]) < 1e-07, 'wrong DC stimulus')
    if kind == 'DC':
        return v
    tag, dt = metrics.TIMESTEPS[PROFILES.index(p)]
    low = LIMITS['inputs'][t][0]
    rows = step.read_wave(folder / 'step.dat', dt, low)
    refs = [{'input_v': u['vin_v'], 'operating_point': {'output_voltage': u['out_v']}} for u in rawdc.values()]
    edges, tails = step.analyze_wave(rows, refs, low)
    initial = {'dc_agreement': all((same(rawdc[0, prof], v) for prof in PROFILES))}
    if not initial['dc_agreement'] or not all((d['agreement_pass'] for d in tails.values())):
        status = 'UNVERIFIED'
    else:
        status = 'PASS' if all((x['status'] == 'PASS' for x in edges.values())) else 'FAIL'
    return dict(
        status=status,
        tag=tag,
        initial_checks=initial,
        edges=edges,
        dc_tail_agreement=tails,
        op=v,
        samples=len(rows)
    )


def decision(t, q, get):
    """Keep failed, numerically unresolved and passing measurements distinct."""
    rawdc = {}
    acs = {}
    steps = []
    info = {'topology': t, 'point': q, 'count': 0}

    def fetch(kind, j, p):
        a = get(t, q, kind, j, p, rawdc)
        info['count'] += 1
        return a

    def end(status, block):
        return dict(info, status=status, stop=block)
    for j, p in PROBES:
        rawdc[j, p] = fetch('DC', j, p)
    d = dc.classify(t, {(p, j): u for (j, p), u in rawdc.items()})
    info.update(
        dc=d,
        max_abs_error_mV=max((abs(v['vin_v'] - v['out_v']) * 1000.0 for v in rawdc.values())),
        max_power_uW=max((v['power_w'] * 1000000.0 for v in rawdc.values())),
        min_delivered_uA=min((v['delivered_a'] * 1000000.0 for v in rawdc.values())),
        max_delivered_uA=max((v['delivered_a'] * 1000000.0 for v in rawdc.values())),
        min_headroom_mV=min((x * 1000.0 for v in rawdc.values() for k, x in v.items() if k.endswith('_margin_v')))
    )
    if d['status'] != 'OP_CHECKS_MET':
        return end('FAIL' if d['status'] == 'OP_VIOLATION' else 'UNVERIFIED', 'DC')
    info['ac'] = []
    for j in (0, 1):
        for p in PROFILES:
            acs[j, p] = fetch('AC', j, p)
        a = ac.pair(*(acs[j, p] for p in PROFILES))
        info['ac'].append(a)
        if a['status'] != 'PASS':
            return end(a['status'], 'AC' + str(j))
    op = {(p, j): {k: v for k, v in r['op'].items() if k != 'inm_v'} for (j, p), r in acs.items()}
    if dc.classify(t, op)['status'] != 'OP_CHECKS_MET':
        return end('UNVERIFIED', 'AC and direct DC decisions differ')
    info.update(
        min_gain_dB=min(v["ac"]["gain_db"] for v in acs.values()),
        min_UGF_MHz=min(v["ac"]["ugf_hz"] for v in acs.values()) / 1e6,
        min_est_PM_deg=min(v["ac"]["pm_deg"] for v in acs.values()),
    )
    for p in PROFILES:
        steps.append(fetch('STEP', 0, p))
    a = metrics.numerical_agreement(steps)
    info.update(step_agreement=a, step_status=[v['status'] for v in steps])
    if not a['pass'] or steps[0]['status'] != steps[1]['status']:
        return end('UNVERIFIED', 'STEP')
    edges = [e for r in steps for e in r['edges'].values()]
    if any((e['settling_time_s'] is None for e in edges)):
        return end('UNVERIFIED', 'STEP')
    info.update(max_settling_ns=max((e['settling_time_s'] * 1000000000.0 for e in edges)), max_overshoot_pct=max((e['overshoot_percent'] for e in edges)))
    need(info['count'] == 10, 'incomplete point')
    return end(steps[0]['status'], 'STEP' if steps[0]['status'] != 'PASS' else 'all')


def verdict(rows):
    if any((v['status'] == 'FAIL' for v in rows)):
        return 'FAIL'
    if any((v['status'] == 'UNVERIFIED' for v in rows)):
        return 'UNVERIFIED'
    if len(rows) == 45 and {tuple(r['point']) for r in rows} == set(POINTS) and all((r['status'] == 'PASS' and r['count'] == 10 for r in rows)):
        return 'PASS'
    return 'INCOMPLETE'
