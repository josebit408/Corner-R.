"""Parse 10 mV follower steps and compare the plateaus with DC solves."""
import math
from . import transient as metrics


def read_wave(path, dt, low):
    rows = []
    for line in path.read_text().splitlines():
        f = line.split()
        if not f:
            continue
        if not rows and f[0].lower() == 'time':
            if len(f) != 3:
                raise ValueError('Waveform header must have three columns')
            continue
        if len(f) != 3:
            raise ValueError('Waveform needs time/input/output')
        row = tuple((float(v) for v in f))
        if not all((math.isfinite(x) for x in row)) or not 0 <= row[0] <= 2.5e-06 + 1e-12:
            raise ValueError('Nonfinite/out-of-interval waveform')
        if rows and row[0] <= rows[-1][0]:
            raise ValueError('Waveform times must increase')
        expected = metrics.expected_input(row[0]) - 0.45 + low
        if abs(row[1] - expected) > 1e-08:
            raise ValueError('Unexpected transient stimulus')
        rows.append(row)
    if len(rows) < 100 or rows[0][0] > 1e-12 or rows[-1][0] < 2.5e-06 - 1e-12:
        raise ValueError('Incomplete transient')
    if max((b[0] - a[0] for a, b in zip(rows, rows[1:]))) > 1.05 * dt:
        raise ValueError('Transient sampling too coarse')
    return rows


def analyze_wave(rows, dc, low):
    high = low + 0.01
    edges = dict(
        rise=metrics.edge_metrics(rows, 5.02e-07, 1.5e-06, 4e-07, 4.9e-07, low, high),
        fall=metrics.edge_metrics(rows, 1.502e-06, 2.5e-06, 1.4e-06, 1.49e-06, high, low)
    )
    levels = dict(
        pre_step_low=(low, edges['rise']['initial_output_v']),
        upper_tail=(high, edges['rise']['tail_reference_v']),
        final_low_tail=(low, edges['fall']['tail_reference_v'])
    )
    tails = {}
    for name, (v, value) in levels.items():
        refs = [r['operating_point']['output_voltage'] for r in dc if abs(r['input_v'] - v) < 1e-12]
        if len(refs) != 2:
            raise ValueError('Two independent DC plateau references required')
        delta = max((abs(value - r) for r in refs))
        tails[name] = dict(max_dc_discrepancy_v=delta, agreement_pass=delta <= 2e-05)
    return (edges, tails)
