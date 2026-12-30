"""Regenerate the H1 outcome matrix shown on the project page using saved CSVs."""
import csv
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render():
    with (ROOT / "data/repair/decisions.csv").open(encoding="utf-8", newline="") as f:
        cases = {(r["start"], r["method"]): r for r in csv.DictReader(f)}
    if len(cases) != 30:
        raise ValueError("Expected five policies on six starts")
    starts = sorted({key for key, m in cases}, key=lambda key: (cases[key, "cap2"]["initial"] == "PASS", key))
    methods = [("cap2", "Two local moves"), ("cap3", "Extend to radius 3"),
               ("cap4", "Extend to radius 4"), ("adaptive", "Adaptive radius")]
    ink, steel, teal, amber = "#102d44", "#445e70", "#006c5e", "#954415"
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1056" height="378" viewBox="0 0 1056 378" role="img">',
        '<title>H1 repair outcomes by allowed radius and trial order</title>',
        '<desc>Two hot failures recovered locally. The two cold failures required larger '
        'radii. Two other starts passed without repair. Calls include every accepted grid.</desc>',
        '<rect width="1056" height="378" rx="14" fill="#f5f8fa"/>',
        '<g font-family="Arial, Helvetica, sans-serif">',
    ]

    def label(x, y, value, size=17, color=ink, weight=400, align="start"):
        svg.append(f'<text x="{x}" y="{y}" text-anchor="{align}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}">{escape(value)}</text>')

    def box(x, y, w, h, bg, rx=5):
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{bg}"/>')

    label(28, 36, "Which failures did a larger search recover?", 24, ink, 700)
    label(1027, 34, "H1   /   DEVELOPMENT REPLAY", 14, teal, 700, "end")
    for j, (title, color) in enumerate([("Hot UGF", steel), ("Cold phase margin", steel),
                                        ("Passed initially", steel)]):
        x = 245 + 214 * j
        label(x + 102, 73, title, 16, color, 700, "middle")
        box(x, 85, 204, 2, "#ccdae2", 1)
    label(28, 113, "Search policy", 17, steel, 700)
    label(1027, 113, "Logical calls", 17, steel, 700, "end")
    for j, case in enumerate(starts):
        label(294 + 107 * j, 113, case, 16, steel, 400, "middle")
    for i, (method, title) in enumerate(methods):
        y = 125 + i * 49
        color = teal if method == "adaptive" else ink
        label(28, y + 27, title, 18, color, 700 if method == "adaptive" else 400)
        total = 0
        for j, case in enumerate(starts):
            d = cases[case, method]
            total += int(d["logical_calls"])
            if d["initial"] == d["final"] == "PASS":
                text, bg, fg = "Pass", "#e1eaf1", steel
            elif d["recovered"] == "True":
                text, bg, fg = "Repaired", "#d4efe8", teal
            elif d["final"] == "FAIL":
                text, bg, fg = "Fail", "#fce8d5", amber
            else:
                raise ValueError("Unresolved H1 decision")
            x = 245 + 107 * j
            box(x, y, 97, 40, bg)
            label(x + 49, y + 26, text, 16, fg, 700, "middle")
        label(1027, y + 27, f"{total:,}", 20, color, 700, "end")
    box(28, 328, 999, 1, "#ccdae2", 0)
    label(28, 357, "Every pass requires 45 PVT points. H03 and H06 reached the same repaired size at 2.00 pF.", 17, steel)
    return "\n".join(svg + ["</g>", "</svg>", ""])


if __name__ == "__main__":
    (ROOT / "docs" / "repair.svg").write_bytes(render().encode("utf-8"))
