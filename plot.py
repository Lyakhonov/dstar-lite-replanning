import csv
from math import ceil, log10
from pathlib import Path

root = Path(__file__).resolve().parent
with (root/"summary.csv").open() as stream:
    rows = list(csv.DictReader(stream))
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="850" height="355" viewBox="0 0 850 355">',
       '<rect width="850" height="355" fill="white"/>',
       '<g font-family="Arial,sans-serif" font-size="13" fill="#182735">']


def label(x, y, value, anchor="middle", size=13):
    svg.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}">{value}</text>')


def line(x1, y1, x2, y2, color, width=1):
    svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}"/>')


for left, title, series in [
    (60, "Медианное время ответа, мс", [("d_ms", "D* Lite", "#176695"), ("a_ms", "A*", "#b94821")]),
    (480, "Медиана отношений по картам", [("median_ratio", "D* Lite / A*", "#365e43")])
]:
    label(left+145, 28, title, size=17)
    values = [float(row[key]) for row in rows for key, _, _ in series]
    ceiling = max(max(values), 1)
    magnitude = 10**int(log10(ceiling))
    step = ceil(ceiling/4/magnitude*10)*magnitude/10
    top = 4*step
    def y(value):
        return 260-value/top*180
    for tick in range(5):
        value = tick*step
        line(left, y(value), left+290, y(value), "#d9dde0")
        label(left-7, y(value)+4, f"{value:g}", "end")
    if len(series) == 1:
        line(left, y(1), left+290, y(1), "#8a8174")
        label(left+298, y(1)+4, "1", "start")
    for idx, row in enumerate(rows):
        label(left+idx*72.5, 283, row["change_pct"].replace(".",","))
    label(left+145, 313, "Доля переключённых клеток, %")
    for j, (key, name, color) in enumerate(series):
        points = [(left+i*72.5, y(float(row[key]))) for i,row in enumerate(rows)]
        for (x1,y1),(x2,y2) in zip(points,points[1:]):
            line(x1,y1,x2,y2,color,2)
        for x, yy in points:
            svg.append(f'<circle cx="{x}" cy="{yy}" r="4" fill="{color}"/>')
        x = left+65+j*105
        line(x-20, 52, x, 52, color, 3)
        label(x+5, 56, name, "start")
svg.append('</g></svg>')
(root/"results.svg").write_text("\n".join(svg), encoding="utf-8")
