"""Waveform metrics used in the qualified 45-point validation."""
import statistics

STOP = 2.5e-06
STEP = 0.01
TIMESTEPS = (('standard', 2e-10), ('fine', 1e-10))
LIMITS = dict(
    overshoot_percent=10.0,
    settling_time_s=5e-07,
    settling_band_v=0.0001,
    endpoint_tracking_v=0.001,
    step_gain_error=0.02,
    tail_peak_to_peak_v=5e-05,
    tail_half_drift_v=2.5e-05
)
AGREEMENT = dict(
    overshoot_percentage_points=0.5,
    tail_reference_v=2e-05,
    settling_absolute_s=2e-09,
    settling_relative=0.05,
    source_op_node_v=1e-05,
    independent_dc_tail_v=2e-05
)


def expected_input(t):
    if t <= 5e-07:
        return 0.45
    if t < 5.02e-07:
        return 0.45 + STEP * (t - 5e-07) / 2e-09
    if t <= 1.5e-06:
        return 0.46
    if t < 1.502e-06:
        return 0.46 - STEP * (t - 1.5e-06) / 2e-09
    return 0.45


def edge_metrics(rows, start, end, before_start, before_end, low, high):
    before = [r for r in rows if before_start <= r[0] <= before_end]
    after = [r for r in rows if start <= r[0] <= end]
    tail = [r for r in after if r[0] >= end - 1e-07]
    if min(len(before), len(after), len(tail)) < 10:
        raise ValueError('Insufficient samples for step metrics')
    initial = statistics.fmean((r[2] for r in before))
    final = statistics.fmean((r[2] for r in tail))
    amplitude = high - low
    direction = 1 if amplitude > 0 else -1
    gain = (final - initial) / amplitude
    overshoot = max(0.0, max((direction * (r[2] - final) for r in after))) / abs(amplitude) * 100
    outside = [i for i, r in enumerate(after) if abs(r[2] - final) > LIMITS['settling_band_v']]
    settling = after[outside[-1] + 1][0] - start if outside and outside[-1] + 1 < len(after) else None if outside else 0.0
    pp = max((r[2] for r in tail)) - min((r[2] for r in tail))
    drift = abs(statistics.fmean((r[2] for r in tail[:len(tail) // 2])) - statistics.fmean((r[2] for r in tail[len(tail) // 2:])))
    checks = {
        'overshoot': overshoot <= LIMITS['overshoot_percent'],
        'settling': settling is not None and settling <= LIMITS['settling_time_s'],
        'endpoint_tracking': max(abs(initial - low), abs(final - high)) <= LIMITS['endpoint_tracking_v'],
        'step_gain': abs(gain - 1) <= LIMITS['step_gain_error'],
        'tail_flatness': pp <= LIMITS['tail_peak_to_peak_v'] and drift <= LIMITS['tail_half_drift_v']
    }
    return dict(
        overshoot_percent=overshoot,
        settling_time_s=settling,
        initial_output_v=initial,
        tail_reference_v=final,
        endpoint_tracking_error_v=final - high,
        step_gain=gain,
        tail_peak_to_peak_v=pp,
        tail_half_drift_v=drift,
        checks=checks,
        status='PASS' if all(checks.values()) else 'FAIL'
    )


def numerical_agreement(rows):
    answer = {'pass': False, 'notes': [], 'edges': {}}
    if len(rows) != 2 or {r['tag'] for r in rows} != {'standard', 'fine'} or any((r['status'] == 'UNVERIFIED' for r in rows)):
        answer['notes'].append('Two resolved timestep measurements are required')
        return answer
    by_tag = {r['tag']: r for r in rows}
    a, b = (by_tag['standard'], by_tag['fine'])
    def tail_flags(result):
        return {k: v["agreement_pass"] for k, v in result["dc_tail_agreement"].items()}

    if a["initial_checks"] != b["initial_checks"] or tail_flags(a) != tail_flags(b):
        answer['notes'].append('Timesteps disagree on an initial or DC-tail acceptance decision')
    for name in ('rise', 'fall'):
        x, y = (a['edges'][name], b['edges'][name])
        details = dict(
            overshoot_difference_pp=abs(x['overshoot_percent'] - y['overshoot_percent']),
            tail_reference_difference_v=abs(x['tail_reference_v'] - y['tail_reference_v']),
            settling_difference_s=None if x['settling_time_s'] is None or y['settling_time_s'] is None else abs(x['settling_time_s'] - y['settling_time_s'])
        )
        if x['checks'] != y['checks']:
            answer['notes'].append(name + ': acceptance-threshold straddle')
        if (details["overshoot_difference_pp"] > AGREEMENT["overshoot_percentage_points"]
                or details["tail_reference_difference_v"] > AGREEMENT["tail_reference_v"]
                or details["settling_difference_s"] is None
                or details["settling_difference_s"] > max(
                    AGREEMENT["settling_absolute_s"],
                    AGREEMENT["settling_relative"] * y["settling_time_s"],
                )):
            answer['notes'].append(name + ': numerical metric agreement failed or settling unresolved')
        answer['edges'][name] = details
    answer['pass'] = not answer['notes']
    return answer
