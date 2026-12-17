"""Build the offline W2 layout view, retaining all raw runs separately."""

from pathlib import Path
import csv, json, os
from report import read

base = Path(__file__).resolve().parent
os.chdir(base)
data = []
seen = set()
for group in ("default", "validate", "confirm", "long", "cross"):
    for item in read(group):
        raw = item.pop("full")
        item["minutes"] = int(raw[0]["duration"]) // 60
        item["warmup"] = int(raw[0]["warmup"]) // 60
        item["seeds"] = ",".join(r["seed"] for r in raw)
        item["series"] = [[float(v) for v in r["blocks"].split()] for r in raw]
        identity = tuple(
            item[x] for x in ("cards", "policy", "users", "minutes", "warmup", "seeds")
        )
        if identity not in seen:
            seen.add(identity)
            data.append(item)
with open("results/summary.csv", "w", newline="") as f:
    writer = csv.DictWriter(
        f, fieldnames=[k for k in data[0] if k != "series"], extrasaction="ignore"
    )
    writer.writeheader()
    writer.writerows(data)
Path("index.html").write_text(
    Path("template.html.in")
    .read_text()
    .replace("/*DATA*/", json.dumps(data, separators=(",", ":")))
)
