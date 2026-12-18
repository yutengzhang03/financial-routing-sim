"""Download immutable public inputs only; no remote Python or inference requests."""

import argparse, json
from pathlib import Path
from urllib.request import urlopen
from .prepare import W2
from .common import digest


def fetch(dest, url, sha):
    if dest.exists() and digest(dest.read_bytes()) == sha:
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(url, timeout=90) as f:
        data = f.read()
    if digest(data) != sha:
        raise ValueError("Source digest mismatch: " + url)
    dest.write_bytes(data)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    root = parser.parse_args().directory
    for f, x in json.loads(
        (Path(__file__).parent / "sources.json").read_text()
    ).items():
        fetch(root / "raw" / f, x["url"], x["sha256"])
    for m, x in json.loads((W2 / "summary.json").read_text())["models"].items():
        for f, sha in x["assets"].items():
            url = f"https://huggingface.co/{x['model']}/resolve/{x['revision']}/{f}"
            fetch(root / "assets" / m / f, url, sha)


if __name__ == "__main__":
    main()
