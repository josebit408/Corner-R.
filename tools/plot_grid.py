"""Create the README's hot-corner comparison from the frozen control table."""
import csv
import html
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUPPLIES = (1.71, 1.80, 1.89)
PROCESSES = ("tt", "ss", "ff", "sf", "fs")


def render():
    with (ROOT / "data" / "points.csv").open(encoding="utf-8", newline="") as file:
        points = {
            (r["topology"], r["process"], float(r["VDD_V"])): float(r["min_UGF_MHz"])
            for r in csv.DictReader(file) if r["temperature_C"] == "85"
        }
    if len(points) != 30 or min(points.values()) < 10:
        raise ValueError("This figure is for the qualified 85 °C control snapshot.")
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="474" viewBox="0 0 1040 474" role="img">',
        '<title>Minimum unity-gain frequency at 85 °C, in megahertz</title>',
        '<desc>Rows are SKY130A process corners. Columns are supply voltages. '
        'Amber indicates the six single-stage values between 10 and 10.5 MHz.</desc>',
        '<rect width="1040" height="474" fill="#f5f8fa"/>',
        '<g font-family="Arial, Helvetica, sans-serif" fill="#102b42">',
    ]

    def label(x, y, value, size=18, color="#102b42", weight=400, align="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{align}">{html.escape(value)}</text>')

    def rect(x, y, w, h, color, radius=5):
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
                   f'fill="{color}"/>')

    label(34, 46, "Unity-gain frequency at 85 °C", 30, weight=700)
    label(1006, 44, "SKY130A   /   MHz", 18, "#43657b", 700, "end")
    rect(34, 66, 972, 1, "#ccdce5", 0)
    for panel, (top, title) in enumerate((("single", "Single-stage OTA"), ("miller", "Miller OTA"))):
        start = 34 + 508 * panel
        label(start, 105, title, 22, weight=700)
        label(start, 141, "PVT", 15, "#4c6375", 700)
        for col, vdd in enumerate(SUPPLIES):
            label(start + 123 + col * 138, 141, f"{vdd:.2f} V", 17, "#4c6375", 600, "middle")
        for row, proc in enumerate(PROCESSES):
            y = 154 + row * 47
            label(start, y + 27, proc.upper(), 18, weight=700)
            for col, vdd in enumerate(SUPPLIES):
                x = start + 57 + 138 * col
                value = points[top, proc, vdd]
                if value < 10.5:
                    fill, ink = "#ffe2a9", "#793e06"
                elif value < 12:
                    fill, ink = "#c3ebe6", "#075550"
                else:
                    fill, ink = "#11695f", "#ffffff"
                rect(x, y, 132, 41, fill)
                label(x + 66, y + 27, f"{value:.3f}", 19, ink, 600, "middle")
    rect(34, 403, 972, 1, "#ccdce5", 0)
    for x, color, title in ((34, "#ffe2a9", "10 to <10.5"), (201, "#c3ebe6", "10.5 to <12"),
                            (374, "#11695f", "12 or higher")):
        rect(x, 428, 17, 17, color, 3)
        label(x + 26, 443, title, 17, "#344f61")
    label(1006, 443, "Pass limit   ≥ 10 MHz", 18, "#102b42", 700, "end")
    svg += ["</g>", "</svg>"]
    return "\n".join(svg) + "\n"


if __name__ == "__main__":
    (ROOT / "docs" / "hot-grid.svg").write_text(render(), encoding="utf-8")
