"""Self-contained, offline exploration of matched router results."""

from .curve_summary import read
from .calibrate import OUT
import json
from pathlib import Path


def main():
    template = Path(__file__).with_name("curve.html.in").read_text()
    (OUT / "curve.html").write_text(
        template.replace("__ROWS__", json.dumps(read("summary"), separators=(",", ":")))
    )


if __name__ == "__main__":
    main()
