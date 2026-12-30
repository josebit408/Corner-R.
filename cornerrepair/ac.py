"""Decode ngspice logs and compare differential gain measurements."""
import math
import re
from . import ac_metrics
from .common import LIMITS as S, need


def scalars(log, prefix, fields):
    need(
        not re.search('(?im)^\\s*(?:error|fatal|panic|warning)\\b|unknown (?:parameter|subckt)|simulation aborted|unrecognized parameter|timestep too small', log),
        'solver diagnostics, inspect solver.log'
    )
    out = {}
    for k in fields:
        values = re.findall('(?im)^\\s*' + re.escape(prefix + k) + '\\s*=\\s*(\\S+)\\s*$', log)
        need(len(values) == 1, 'expected one ' + k)
        x = float(values[0])
        need(math.isfinite(x), 'nonfinite ' + k)
        out[k] = x
    return out


def acresult(profile, log, raw, ref):
    v = scalars(log, 'cr_', list(ref) + ['inm_v'])
    notes = []
    for name, x in ref.items():
        tol = 1e-05 if name.endswith('_v') else max(1e-12, abs(x) * 0.001)
        if abs(v[name] - x) > tol:
            notes.append('DC baseline mismatch ' + name)
    if abs(v['out_v'] - v['inm_v']) > 1e-05:
        notes.append('feedback bias mismatch')
    curve = ac_metrics.parse_response(raw)
    ppd = S['points_per_decade'][profile]
    need(
        abs(curve[0][0] - 1) < 1e-06 and curve[-1][0] >= 1000000000.0 * 0.98 and (len(curve) >= ppd * 9 - 1),
        'incomplete AC sweep'
    )
    need(all((abs(math.log10(b[0] / a[0]) * ppd - 1) < 0.02 for a, b in zip(curve, curve[1:]))), 'nonuniform AC data')
    r = ac_metrics.analyze_rows(curve)
    notes.extend(r['measurement_notes'])
    m = dict(gain_db=r['gain_low_frequency_db'], ugf_hz=r['unity_gain_frequency_hz'], pm_deg=r['phase_margin_deg'])
    if any((x is None for x in m.values())):
        notes.append('no unique valid crossing')
    elif not 0 <= m['pm_deg'] <= 180:
        notes.append('phase outside qualification interval')
    flags = []
    if not notes:
        for key, limit in [
            ('gain_db', 'gain_db_min'),
            ('ugf_hz', 'ugf_hz_min'),
            ('pm_deg', 'estimated_pm_deg_min')
        ]:
            if m[key] < S['ac_targets'][limit]:
                flags.append(key)
    return dict(
        op=v,
        ac=m,
        crossings=r['unity_gain_crossings'],
        issues=notes,
        violations=flags,
        samples=len(curve)
    )


def pair(a, b):
    if not a or not b or a.get('issues') or b.get('issues'):
        return dict(status='UNVERIFIED', reason='missing or inconsistent evidence')
    t = S['ac_agreement']
    x, y = (a['ac'], b['ac'])
    delta = {
        'gain_db': abs(x['gain_db'] - y['gain_db']),
        'pm_deg': abs(x['pm_deg'] - y['pm_deg']),
        'ugf_relative': abs(x['ugf_hz'] / y['ugf_hz'] - 1),
        'node_v': max((abs(a['op'][k] - b['op'][k]) for k in a['op'] if k.endswith('_v')))
    }
    if a['violations'] != b['violations'] or any((delta[k] > t[k] for k in delta)):
        return dict(status='UNVERIFIED', reason='profile conflict', delta=delta)
    return dict(
        status='FAIL' if a['violations'] else 'PASS',
        violations=a['violations'],
        delta=delta,
        minimum={k: min(x[k], y[k]) for k in x}
    )
