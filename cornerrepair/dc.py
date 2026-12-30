"""Compare two numerical profiles at both DC input levels."""
from .common import LIMITS as CFG


def classify(top, rows):
    """Pair both profiles at both inputs. A violation is an OP diagnostic only."""
    flags = []
    gains = []
    for profile in CFG['profiles']:
        lo, hi = [rows[profile, j] for j in (0, 1)]
        issues = []
        for v in [lo, hi]:
            tests = {
                'power': 0 < v['power_w'] <= CFG['power_limit_w'],
                'tracking': abs(v['out_v'] - v['vin_v']) <= CFG['tracking_limit_v'],
                'sink': abs(v['sink_a'] / 1.3e-05 - 1) <= CFG['current_relative_tolerance'],
                'delivery': abs(v['delivered_a'] / (1.3e-05 if top == 'single' else 1e-05) - 1) <= CFG['current_relative_tolerance']
            }
            tests.update({k: x >= 0 if k.endswith('_margin_v') else x > 0 for k, x in v.items() if k.endswith(('_margin_v', '_forward_v'))})
            issues.append(sorted((k for k, ok in tests.items() if not ok)))
        gain = (hi['out_v'] - lo['out_v']) / (hi['vin_v'] - lo['vin_v'])
        gains.append(gain)
        flags.append([*issues, abs(gain - 1) > CFG['ac_targets']['dc_step_gain_error_max']])
    agrees = flags[0] == flags[1]
    for j in (0, 1):
        a, b = (rows['standard', j], rows['refined', j])
        for k in a:
            tol = 1e-05 if k.endswith('_v') else max(1e-12, 0.001 * max(abs(a[k]), abs(b[k])))
            if abs(a[k] - b[k]) > tol:
                agrees = False
    verdict = 'UNVERIFIED' if not agrees else 'OP_VIOLATION' if any(flags[0]) else 'OP_CHECKS_MET'
    return dict(status=verdict, profile_flags=flags, dc_step_gain=gains)
