"""Bounded two-variable search and its coordinate baseline.

The solver callback is injected. A method counts each distinct job it asks
for, even if another method has already measured that design.
"""
import json
import itertools
import math
import re
from pathlib import Path
from . import grid as g, dc, ac
from .common import need

ROOT = Path(__file__).resolve().parent
CFG = json.loads((ROOT / 'designs.json').read_text())
STARTS = tuple(((label, t, (i, j)) for label, t, i, j in CFG['cohort']))
H = ('sf', 1.71, 85)
T = ('sf', 1.71, -20)
L = ('fs', 1.71, -20)
P = ('fs', 1.89, -20)
G = ('fs', 1.89, 85)
N = ('tt', 1.8, 27)


def schedule(t):
    """Static risk priority, starting at the worst control UGF point."""
    order = [H, L, P, G, T, N] if t == 'single' else [H, T, G, L, P, N]
    return tuple(order + [q for q in g.POINTS if q not in order])


def legal(t, x):
    return len(x) == 2 and all((type(i) is int and a <= i <= b for i, (a, b) in zip(x, CFG['bounds'][t])))


def render(text, t, x):
    """Replace both input sides together, keeping all fixed mirror devices."""
    need(legal(t, x), 'illegal unit tuple')
    n, m = x
    prefix, core = text.split('.subckt cornerrepair_ota')
    active, tail = core.split('.ends cornerrepair_ota')
    lines = []
    seen = set()
    for line in active.splitlines():
        tag = line.split()[0] if line.split() else ''
        if t == 'single' and tag in ('X1p1', 'X2p1'):
            seen.add(tag)
            continue
        if tag in ('X1', 'X2') or (t == 'single' and tag == 'X7'):
            seen.add(tag)
            count = m if tag == 'X7' else n
            width = '10' if t == 'single' else '2.5'
            new, number = re.subn('\\bW=[0-9.]+', 'W=' + width, line)
            need(number == 1 and new.endswith('nf=1'), 'unexpected MOS template')
            for i in range(count):
                suffix = '' if i == 0 else f'u{i}'
                lines.append(tag + suffix + new[len(tag):])
        elif t == 'miller' and tag == 'Cc':
            need(line == 'Cc ncomp out 2p', 'Cc changed')
            seen.add(tag)
            lines.extend((f'Ccu{i} ncomp out 0.25p' for i in range(m)))
        else:
            lines.append(line)
    need(
        seen == ({'X1', 'X2', 'X1p1', 'X2p1', 'X7'} if t == 'single' else {'X1', 'X2', 'Cc'}),
        'transistor group mismatch'
    )
    out = prefix + '.subckt cornerrepair_ota' + '\n'.join(lines) + '\n.ends cornerrepair_ota' + tail
    return out


def identity(case, x, q, kind, j, p):
    label, t, start = case
    return label + f'_u{x[0]}v{x[1]}_' + g.job(t, q, kind, j, p)


def dc_margins(t, raw):
    vs = list(raw.values())
    target = 13 if t == 'single' else 10
    z = [min(((1 - (v['out_v'] - v['vin_v']) * sign * 1000) / 0.1 for v in vs)) for sign in (1, -1)]
    z.extend([min(((500 - v['power_w'] * 1000000.0) / 50 for v in vs)), min((v['power_w'] * 1000000.0 / 50 for v in vs))])
    for field, nom in [('sink_a', 13), ('delivered_a', target)]:
        for sign in (1, -1):
            z.append(min(((0.1 - sign * (v[field] * 1000000.0 / nom - 1)) / 0.02 for v in vs)))
    for key in sorted(vs[0]):
        if key.endswith(('_margin_v', '_forward_v')):
            z.append(min((v[key] for v in vs)) / 0.02)
    for p in g.PROFILES:
        lo, hi = (raw[0, p], raw[1, p])
        z.append((0.02 - abs((hi['out_v'] - lo['out_v']) / (hi['vin_v'] - lo['vin_v']) - 1)) / 0.005)
    return tuple(z)


def ac_margins(rows):
    return tuple((min(((r['ac'][k] - v) / scale for r in rows)) for k, v, scale in [
        ('gain_db', 55, 2),
        ('ugf_hz', 10000000.0, 500000.0),
        ('pm_deg', 60, 5)
    ]))


class Limit(Exception):
    pass


class Arm:
    """Charge each distinct measurement once in an arm, even if physically shared."""

    def __init__(self, case, method, fetch):
        self.case = case
        self.label, self.top, self.start = case
        self.method = method
        self.fetch = fetch
        self.used = {}
        self.cache = {}
        self.points = {}
        self.polls = []
        self.path = []
        self.phase = 'initial'
        self.initial = 'UNVERIFIED'

    def get(self, x, q, kind, j, p, raw):
        k = identity(self.case, x, q, kind, j, p)
        if k not in self.cache:
            if len(self.used) >= CFG['max_calls_per_arm']:
                raise Limit()
            self.cache[k] = self.fetch(self.case, x, q, kind, j, p, raw, self.method, self.phase)
            self.used[k] = self.phase
        return self.cache[k]

    def static(self, x, q, dc_only=False):
        """The same OP/AC tests as the physical grid. No archived value reuse."""
        t = self.top
        raw = {}
        data = dict(q=list(q), code=list(x), dc_only=dc_only)
        self.points[f'{x[0]}_{x[1]}_{g.slug(q)}_{int(dc_only)}'] = data

        def end(status, where, z=None):
            data.update(status=status, block=where, z=z)
            return data
        for j, p in g.PROBES:
            raw[j, p] = self.get(x, q, 'DC', j, p, raw)
        d = dc.classify(t, {(p, j): v for (j, p), v in raw.items()})
        data['dc'] = d
        if d['status'] == 'UNVERIFIED':
            return end('UNVERIFIED', 'DC')
        z = dc_margins(t, raw)
        if d['status'] != 'OP_CHECKS_MET':
            return end('FAIL', 'DC', z)
        if dc_only:
            return end('PASS', 'DC', z)
        aa = {}
        data['ac'] = []
        for j in (0, 1):
            for p in g.PROFILES:
                aa[j, p] = self.get(x, q, 'AC', j, p, raw)
            pair = ac.pair(*(aa[j, p] for p in g.PROFILES))
            data['ac'].append(pair)
            if pair['status'] == 'UNVERIFIED':
                return end('UNVERIFIED', 'AC' + str(j))
            if pair['status'] == 'FAIL':
                return end('FAIL', 'AC' + str(j), z + ac_margins(aa.values()))
        op = {(p, j): {k: v for k, v in r['op'].items() if k != 'inm_v'} for (j, p), r in aa.items()}
        if dc.classify(t, op)['status'] != 'OP_CHECKS_MET':
            return end('UNVERIFIED', 'OP conflict')
        return end('PASS', 'AC1', z + ac_margins(aa.values()))

    def check(self, x):
        """All required static blocks precede any step. Reuse only within exact geometry."""
        order = schedule(self.top)
        row = dict(code=list(x), static_pass=0, all_pass=0, status='UNVERIFIED')
        self.path.append(row)
        for q in order:
            r = self.static(x, q)
            if r['status'] != 'PASS':
                row.update(status=r['status'], witness=list(q), block=r['block'])
                return row
            row['static_pass'] += 1
        for q in order:
            r = g.decision(self.top, q, lambda t, q, k, j, p, dc: self.get(x, q, k, j, p, dc))
            if r['status'] != 'PASS':
                row.update(status=r['status'], witness=list(q), block=r['stop'])
                return row
            row['all_pass'] += 1
        need(row['all_pass'] == 45 and row['static_pass'] == 45, 'grid coverage')
        row['status'] = 'PASS'
        return row

    def select(self, x, witness):
        """Select a measured improvement on a fixed two-point diagnostic panel."""
        t = self.top
        q = tuple(witness['witness'])
        if witness['block'] == 'STEP':
            return (None, 'transient-only failure outside static repair')
        secondary = (L if t == 'single' else T) if q == H else H
        panel = []
        for point in (q, secondary):
            r = self.static(x, point)
            if r['status'] == 'UNVERIFIED':
                return (None, 'uncertain diagnostic panel')
            panel.append((point, r['block']))

        # Evaluate the same set of metrics on each neighboring design.
        def margins(y):
            z = []
            for point, stop in panel:
                raw = {}
                for j, p in g.PROBES:
                    raw[j, p] = self.get(y, point, 'DC', j, p, raw)
                d = dc.classify(self.top, {(p, j): v for (j, p), v in raw.items()})
                if d['status'] == 'UNVERIFIED':
                    return None
                z.extend(dc_margins(self.top, raw))
                if stop == 'DC':
                    continue
                if d['status'] != 'OP_CHECKS_MET':
                    return None
                a = {}
                for j in range(1 if stop == 'AC0' else 2):
                    for p in g.PROFILES:
                        a[j, p] = self.get(y, point, 'AC', j, p, raw)
                    if ac.pair(*(a[j, p] for p in g.PROFILES))['status'] == 'UNVERIFIED':
                        return None
                z.extend(ac_margins(a.values()))
            return tuple(z)
        base = margins(x)
        if not base or min(base) >= 0:
            return (None, 'no usable signed violation')
        poll = dict(code=x, panel=panel, base=base, axis=[], joint=[], selected=None)
        self.polls.append(poll)

        # A previously nonnegative component cannot cross into violation.
        def merit(v, y):
            if v is None or len(v) != len(base) or any((not math.isfinite(b) or a >= 0 > b for a, b in zip(base, v))):
                return None
            qual = lambda z: (min(1, min(z)), sum((min(1, b) for b in z)))
            if qual(v) <= qual(base):
                return None
            return (qual(v), -sum((a != b for a, b in zip(x, y))), tuple((-c for c in y)))
        candidates = {}
        probe = {}
        for axis, s in itertools.product(range(2), (-1, 1)):
            y = list(x)
            y[axis] += s
            y = tuple(y)
            if not legal(t, y):
                continue
            z = margins(y)
            rank = merit(z, y)
            poll['axis'].append(dict(code=y, z=z, merit=rank))
            if z is not None:
                probe[axis, s] = z
            if rank is not None:
                candidates[y] = rank
        if self.method == 'maximin':
            # Estimate both-axis changes by adding measured one-sided differences.
            joint = {}
            for a, b in itertools.product((-1, 1), repeat=2):
                y = (x[0] + a, x[1] + b)
                if not legal(t, y) or (0, a) not in probe or (1, b) not in probe:
                    continue
                z = tuple((u + v - w for u, v, w in zip(probe[0, a], probe[1, b], base)))
                rank = merit(z, y)
                poll['joint'].append(dict(code=y, prediction=z, merit=rank))
                if rank is not None:
                    joint[y] = rank
            # A prediction can select a probe. Only a new measurement can win.
            if joint:
                y = max(joint, key=joint.get)
                if not candidates or joint[y] > max(candidates.values()):
                    z = margins(y)
                    rank = merit(z, y)
                    poll['joint_measured'] = dict(code=y, z=z, merit=rank)
                    if rank is not None:
                        candidates[y] = rank
        for visited in self.path:
            candidates.pop(tuple(visited['code']), None)
        if not candidates:
            return (None, 'no verified improving legal move')
        y = max(candidates, key=candidates.get)
        poll['selected'] = y
        return (y, 'measured improvement')

    def run(self):
        """Stop at acceptance, an unresolved result, or the search limit."""
        x = self.start
        reason = ''
        final = 'UNVERIFIED'
        try:
            for i in range(CFG['max_rounds'] + 1):
                self.phase = f'grid{i}'
                r = self.check(x)
                final = r['status']
                if not i:
                    self.initial = final
                if final == 'PASS':
                    reason = '45 points passed'
                    break
                if final == 'UNVERIFIED':
                    reason = 'numerical disagreement'
                    break
                if i == CFG['max_rounds']:
                    reason = 'round limit'
                    break
                self.phase = f'poll{i + 1}'
                y, reason = self.select(x, r)
                if y is None:
                    break
                x = y
        except Limit:
            final = 'UNVERIFIED'
            reason = 'call limit'
        return dict(
            case=self.label,
            topology=self.top,
            method=self.method,
            initial=self.initial,
            final=final,
            code=x,
            recovered=self.initial == 'FAIL' and final == 'PASS' and (x != self.start),
            reason=reason,
            calls=len(self.used),
            path=self.path,
            polls=self.polls,
            used=self.used,
            points=self.points
        )


def outcomes(done):
    """Define the denominator at the initial test, before any attempted repair."""
    out = {}
    for m in CFG['methods']:
        arm = [r for r in done if r['method'] == m]
        ids = [r['case'] for r in arm]
        need(len(ids) == len(set(ids)), 'duplicate start')
        f = [r for r in arm if r['initial'] == 'FAIL']
        n = sum((r['recovered'] for r in f))
        for r in arm:
            if r['final'] == 'PASS':
                need(r['path'][-1]['all_pass'] == 45, 'incomplete decision')
        out[m] = dict(
            starts=len(arm),
            initial_fail=len(f),
            initial_pass=sum((r['initial'] == 'PASS' for r in arm)),
            original_unverified=sum((r['initial'] == 'UNVERIFIED' for r in arm)),
            unresolved_repairs=sum((r['final'] == 'UNVERIFIED' for r in f)),
            recovered=n,
            recovery=n / len(f) if f else None,
            logical_calls=sum((r['calls'] for r in arm))
        )
    return out
