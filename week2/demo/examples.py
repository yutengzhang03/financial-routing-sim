"""Extract the six tagged tasks from one matched cohort, with original reference answers."""

import argparse
import json
from pathlib import Path

from week2.baseline.day5 import LOAD, MODES, SEED, annotation, cohort, execute, extract

EXAMPLES = {
    "t00097": "Single_MRO/2009/page_139.pdf-1",
    "t00143": "Single_INTC/2013/page_33.pdf-1",
    "t00213": "Single_STT/2009/page_73.pdf-3",
    "t00551": "Double_GS/2012/page_165.pdf",
    "t00575": "Single_BLL/2007/page_47.pdf-3",
    "t00478": "Single_IPG/2008/page_21.pdf-3",
}


def build(archive):
    tasks = cohort(LOAD, SEED)
    runs = {key: execute(tasks, SEED, scenario, keep_trace=True) for key, scenario in MODES.items()}
    examples = []
    for task_id, case in EXAMPLES.items():
        record = extract(task_id, case, replays=runs)
        record["benchmark"] = annotation(archive, case)
        examples.append(record)
    assert json.loads(json.dumps(examples[0])) == json.loads(
        (Path(__file__).parents[1] / "baseline/d5/trace.json").read_text()
    )
    Path(__file__).with_name("examples.json").write_text(json.dumps(examples, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    build(parser.parse_args().archive)
