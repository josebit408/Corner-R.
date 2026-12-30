"""Validated, standard-library AC measurements from ngspice wrdata output.

Expected columns are frequency, output real/imaginary, differential-input
real/imaginary. Phase is unwrapped between samples. A scalar phase margin is
reported only for one downward unity-gain crossing with positive low-frequency
gain and the expected noninverting phase convention. This is not a general
closed-loop stability proof.
"""

from decimal import Decimal, InvalidOperation
import math
from pathlib import Path


MIN_DIFFERENTIAL_MAGNITUDE = 1e-12
ZERO_DB_TOLERANCE = 1e-10


def _number(token, line_number):
    try:
        value = float(token)
    except ValueError as exc:
        raise ValueError("Non-numeric data on line %d: %r" % (line_number, token)) from exc
    if not math.isfinite(value):
        raise ValueError("Non-finite data on line %d." % line_number)
    if value == 0.0:
        try:
            if Decimal(token) != 0:
                raise ValueError("Numeric underflow on line %d: %r" % (line_number, token))
        except InvalidOperation as exc:
            raise ValueError("Invalid numeric data on line %d." % line_number) from exc
    return value


def _validate_rows(rows):
    if len(rows) < 3:
        raise ValueError("At least three AC samples are required.")
    previous = 0.0
    for index, row in enumerate(rows):
        if len(row) != 5:
            raise ValueError("AC sample %d must contain exactly five columns." % index)
        if not all(math.isfinite(value) for value in row):
            raise ValueError("AC sample %d contains non-finite values." % index)
        frequency = row[0]
        if frequency <= 0.0 or frequency <= previous:
            raise ValueError("Frequencies must be positive and strictly increasing.")
        previous = frequency
        if abs(complex(row[3], row[4])) < MIN_DIFFERENTIAL_MAGNITUDE:
            raise ValueError("Differential input is zero or too small at %.9g Hz." % frequency)


def parse_response(text):
    """Parse a five-column wrdata table, with or without its standard header."""
    rows = []
    first_nonempty = True
    for line_number, line in enumerate(text.splitlines(), 1):
        fields = line.split()
        if not fields:
            continue
        if first_nonempty and fields[0].lower() in ("frequency", "frequency_hz", "freq"):
            if len(fields) != 5:
                raise ValueError("AC header must name exactly five columns.")
            first_nonempty = False
            continue
        first_nonempty = False
        if len(fields) != 5:
            raise ValueError("Expected five columns on line %d; found %d." % (line_number, len(fields)))
        rows.append(tuple(_number(token, line_number) for token in fields))
    _validate_rows(rows)
    return rows


def _sign(value):
    if value > ZERO_DB_TOLERANCE:
        return 1
    if value < -ZERO_DB_TOLERANCE:
        return -1
    return 0


def _interpolate_row(left, right, fraction):
    frequency = math.exp(math.log(left[0]) + fraction * (math.log(right[0]) - math.log(left[0])))
    phase = left[2] + fraction * (right[2] - left[2])
    return frequency, phase


def _crossings(rows):
    signs = [_sign(row[1]) for row in rows]
    crossings = []
    notes = []
    index = 0
    while index < len(rows):
        if signs[index] == 0:
            end = index
            while end + 1 < len(rows) and signs[end + 1] == 0:
                end += 1
            left_sign = signs[index - 1] if index else None
            right_sign = signs[end + 1] if end + 1 < len(rows) else None
            if end > index:
                # A flat sampled 0-dB interval has no unique crossing frequency.
                frequency, phase = _interpolate_row(rows[index], rows[end], 0.5)
                direction = "touch"
                notes.append("A sampled 0-dB plateau prevents a unique unity-gain/phase-margin measurement.")
            else:
                frequency, _, phase = rows[index]
                if (left_sign, right_sign) == (1, -1):
                    direction = "falling"
                elif (left_sign, right_sign) == (-1, 1):
                    direction = "rising"
                elif left_sign is None and right_sign is not None:
                    direction = "falling" if right_sign < 0 else "rising"
                elif right_sign is None and left_sign is not None:
                    direction = "falling" if left_sign > 0 else "rising"
                else:
                    direction = "touch"
            crossings.append({"frequency_hz": frequency, "phase_deg": phase, "direction": direction})
            index = end + 1
            continue
        if index + 1 < len(rows) and signs[index + 1] != 0 and signs[index] != signs[index + 1]:
            left, right = rows[index], rows[index + 1]
            fraction = -left[1] / (right[1] - left[1])
            frequency, phase = _interpolate_row(left, right, fraction)
            crossings.append({
                "frequency_hz": frequency,
                "phase_deg": phase,
                "direction": "falling" if signs[index] > 0 else "rising",
            })
        index += 1
    return crossings, notes


def analyze_rows(raw_rows):
    """Measure complex differential gain; invalid data raises ValueError."""
    raw_rows = list(raw_rows)
    _validate_rows(raw_rows)
    rows = []
    previous_raw_phase = None
    unwrapped_phase = None
    for frequency, out_real, out_imag, diff_real, diff_imag in raw_rows:
        gain = complex(out_real, out_imag) / complex(diff_real, diff_imag)
        if not (math.isfinite(gain.real) and math.isfinite(gain.imag)):
            raise ValueError("Gain overflow or non-finite gain at %.9g Hz." % frequency)
        magnitude = abs(gain)
        if magnitude == 0.0:
            raise ValueError("Zero or numerically underflowed gain at %.9g Hz; phase is undefined." % frequency)
        if not math.isfinite(magnitude):
            raise ValueError("Gain magnitude overflow at %.9g Hz." % frequency)
        gain_db = 20.0 * math.log10(magnitude)
        raw_phase = math.degrees(math.atan2(gain.imag, gain.real))
        if previous_raw_phase is None:
            unwrapped_phase = raw_phase
        else:
            delta = raw_phase - previous_raw_phase
            while delta > 180.0:
                delta -= 360.0
            while delta <= -180.0:
                delta += 360.0
            unwrapped_phase += delta
        previous_raw_phase = raw_phase
        rows.append((frequency, gain_db, unwrapped_phase))

    crossings, notes = _crossings(rows)
    unity_frequency = None
    phase_margin = None
    if not crossings:
        notes.append("No unity-gain crossing was observed within the simulated frequency range; no extrapolation was used.")
    elif len(crossings) != 1:
        notes.append("Multiple unity-gain crossings were observed; scalar phase margin is not reported.")
    elif crossings[0]["direction"] != "falling":
        notes.append("The only unity-gain event is not a downward crossing; scalar phase margin is not reported.")
    elif rows[0][1] <= ZERO_DB_TOLERANCE:
        notes.append("The lowest-frequency gain is not above unity; a conventional amplifier phase margin is not reported.")
    else:
        unity_frequency = crossings[0]["frequency_hz"]
        if abs(rows[0][2]) >= 90.0:
            notes.append("Low-frequency phase does not match the noninverting convention; scalar phase margin is not reported.")
        else:
            phase_margin = 180.0 + crossings[0]["phase_deg"]
    return {
        "rows": rows,
        "gain_low_frequency_db": rows[0][1],
        "low_frequency_hz": rows[0][0],
        "unity_gain_crossings": crossings,
        "unity_gain_frequency_hz": unity_frequency,
        "phase_margin_deg": phase_margin,
        "measurement_notes": notes,
    }


def analyze_response(path):
    """Read and analyze an ngspice AC export at *path*."""
    return analyze_rows(parse_response(Path(path).read_text(encoding="utf-8")))
