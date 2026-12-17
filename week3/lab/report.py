"""Portable offline briefing from checked CSVs. No server or CDN required."""

from base64 import b64encode
import json
from pathlib import Path
from .calibrate import OUT
from .summarize import read


def main():
    html = Path(__file__).with_name("report.html.in").read_text()
    keys = ["summary", "macro", "people_summary", "calibration", "sensitivity_summary"]
    data = {key: read(key + ".csv") for key in keys}
    data["calibration"] = [r for r in data["calibration"] if r["action"] == "all"]
    html = html.replace(
        "__DATA__",
        json.dumps(data, separators=(",", ":"), allow_nan=False).replace(
            "<", "\\u003c"
        ),
    )
    for name in ["paired", "impact", "calibration", "people", "rhythm"]:
        html = html.replace(
            "__" + name + "__",
            "data:image/png;base64,"
            + b64encode((OUT / (name + ".png")).read_bytes()).decode(),
        )
    (OUT / "index.html").write_text(html)


if __name__ == "__main__":
    main()
