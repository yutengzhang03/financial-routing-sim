"""Invoke a local Laya checkpoint on an actual state + candidate choices request."""

import json, sys
from pathlib import Path
import laya, torch

torch.set_num_threads(1)
prompt = json.loads(Path(__file__).with_name("questions.json").read_text())
model = laya.load(str(Path(sys.argv[1]).resolve()), device="cpu")
examples = [
    {"current_question": "What was operating profit in 2023?", "prior_questions": []},
    {
        "current_question": "By what percentage did operating profit change between those years?",
        "prior_questions": [
            "What was operating profit in 2022?",
            "What was operating profit in 2023?",
        ],
    },
    {"current_question": "2023 年的营业收入是多少？", "prior_questions": []},
    {
        "current_question": "那两年的营业收入相差多少？",
        "prior_questions": ["2022 年营业收入是多少？", "2023 年呢？"],
    },
]
for state in examples:
    a = model.predict(state, prompt)["answers"]
    print(json.dumps({"state": state, "answers": a}, ensure_ascii=False))
