"""Construct a schematic bench from a template and a local SKY130A model path."""
import itertools
import re
from functools import lru_cache

from .common import LIMITS, ROOT, need, once
from .transient import TIMESTEPS

TOPS = ("single", "miller")
PROFILES = ("standard", "refined")
PROBES = tuple(itertools.product((0, 1), PROFILES))
SUITES = tuple((k, j, p) for k in ("DC", "AC") for j, p in PROBES) + tuple(
    ("STEP", 0, p) for p in PROFILES
)
FULL = tuple(itertools.product(
    ("tt", "ss", "ff", "sf", "fs"), (1.71, 1.80, 1.89), (-20, 27, 85)
))

# The four original anchor points have historical titles and prior measurements.
ANCHORS = {
    ("tt", 1.80, 27): "N",
    ("sf", 1.71, 85): "H",
    ("sf", 1.71, -20): "T",
    ("fs", 1.89, -20): "P",
}
CORE = list(ANCHORS)
CORE.extend(q for q in FULL if q not in CORE and q[1:] in (
    (1.8, 27), (1.71, 85), (1.71 if q[0] == "sf" else 1.89, -20)
))
POINTS = tuple(CORE + [q for q in FULL if q not in CORE])


def slug(point):
    proc, vdd, temp = point
    return f"{proc}_{round(vdd * 100):03d}_{str(temp).replace('-', 'm')}"


def job(top, point, kind, j, profile):
    return f"{top}_{slug(point)}_{kind}_{j}_{profile}"


@lru_cache(maxsize=2)
def template(top):
    need(top in TOPS, "Unknown topology")
    return (ROOT / "netlists" / f"{top}.cir.in").read_text(encoding="utf-8")


def monitors(top):
    return re.findall(r"^print cr_(\w+)$", template(top), re.MULTILINE)


def generate(top, point, kind, j, profile, library):
    """Generate one control deck. Supply an absolute library path for live runs."""
    need(point in POINTS and (kind, j, profile) in SUITES, "Unknown bench")
    need(str(library) and not any(c in str(library) for c in '\n\r"'), "Bad library path")
    proc, vdd, temp = point
    lo, hi = LIMITS["inputs"][top]
    vin = (lo, hi)[j]
    title = job(top, point, kind, j, profile)
    if point in ANCHORS:
        title = f"CornerRepair bias pilot {top} {ANCHORS[point]} {profile}"
    fields = dict(TITLE=title, PROCESS=proc, VDD=vdd, TEMPERATURE=temp, INPUT=vin,
                  OPTIONS=LIMITS["profiles"][profile])
    text = template(top)
    for name, value in fields.items():
        text = once(text, f"@{name}@", str(value))
    if kind == "AC":
        fb = LIMITS["feedback_components"][profile]
        ppd = LIMITS["points_per_decade"][profile]
        drive = (
            f"VIN inp 0 DC {vin} AC 0.5 0\nVexc stim 0 DC {vin} AC 0.5 180\n"
            f'Lhold out inm {fb["ldc_h"]:.12g}\nCinject stim inm {fb["cac_f"]:.12g}\n'
        )
        text = once(text, f"VIN inp 0 {vin}\n", drive)
        text = once(text, "Xamp inp out out ", "Xamp inp inm out ")
        text = once(text, "\nquit\n", f"""
let cr_inm_v = v(inm)
print cr_inm_v
set wr_singlescale
set wr_vecnames
ac dec {ppd} 1 1e9
let out_re = real(v(out))
let out_im = imag(v(out))
let diff_re = real(v(inp)-v(inm))
let diff_im = imag(v(inp)-v(inm))
wrdata response.dat out_re out_im diff_re diff_im
quit
""")
    elif kind == "STEP":
        dt = TIMESTEPS[PROFILES.index(profile)][1]
        drive = (
            f"VIN inp 0 DC {lo} PWL(0 {lo} 0.5u {lo} 0.502u {hi} "
            f"1.5u {hi} 1.502u {lo} 2.5u {lo})\n"
        )
        text = once(text, f"VIN inp 0 {lo}\n", drive)
        text = once(text, "\nquit\n", (
            f"\nset wr_singlescale\nset wr_vecnames\ntran {dt:.12g} 2.5u 0 {dt:.12g}\n"
            "wrdata step.dat v(inp) v(out)\nquit\n"
        ))
    return once(text, "@LIBRARY@", str(library))
