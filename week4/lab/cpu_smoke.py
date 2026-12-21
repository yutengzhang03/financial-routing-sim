"""Optional CPU integration test. No external checkpoint, CUDA or network."""

from tempfile import TemporaryDirectory
from pathlib import Path
import torch, transformers
from week4.lab.hardware import native, summary, config
from week4.lab.pipeline import read


def main():
    torch.manual_seed(301)
    model = transformers.LlamaForCausalLM(
        transformers.LlamaConfig(
            vocab_size=64,
            hidden_size=32,
            intermediate_size=64,
            num_hidden_layers=1,
            num_attention_heads=4,
            num_key_value_heads=2,
            max_position_embeddings=256,
        )
    )
    with TemporaryDirectory() as root:
        model.save_pretrained(root)
        p = config(read(Path(__file__).parent / "examples/gpu.json"))
        p.update(
            contexts=[8, 32, 96],
            batches=[1, 2, 4],
            tokens=8,
            gpu="CPU",
            model="random-tiny-llama",
            version="test",
            precision="FP32",
        )
        result = native(p, root, "cpu")
        table = summary(result)
        assert len(result["rows"]) == 36 and len(table["points"]) == 9
        assert all(x["valid"] for x in table["points"])
        print("CPU smoke: 9/9 points, 36 forward runs, no GPU data exported")


if __name__ == "__main__":
    main()
