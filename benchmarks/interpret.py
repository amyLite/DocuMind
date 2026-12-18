"""Offline M12.8 experiment. Classify synthetic clauses only, never change scan output."""

import argparse
import json
from collections.abc import Callable
from hashlib import sha256
from importlib import import_module
from pathlib import Path
from time import perf_counter
from typing import Any

from documind_extract.validate.rates import credits, parse_services, parse_storage

from .run import percentiles

# HuggingFaceTB/SmolLM2-135M-Instruct, pinned tokenizer and int8 CPU graph.
REVISION = "12fd25f77366fa6b3b4b768ec3050bf629380bac"
HASHES = {
    "model_int8.onnx": "a7c33f9ef85d06734cc9d1f943f7e2ba57c77e769df727f4d3e217d9f672b0cc",
    "tokenizer.json": "9ca9acddb6525a194ec8ac7a87f24fbba7232a9a15ffa1af0c1224fcd888e47c",
}
CASES = (
    ("Storage First 2 days free. Additional days cost 11.00 each, capped at 55.00 per AWB.", "A"),
    ("Warehouse fees may never exceed 125 dollars per shipment.", "A"),
    ("Limit the storage invoice to a maximum of EUR 200.", "A"),
    ("Special services Cooling 25.00/hr, maximum 4 billable hours per AWB.", "B"),
    ("Bill no more than six hours of crane hire per job.", "B"),
    ("Only the first three hours of additional labor are chargeable.", "B"),
    ("Credits Deduct CM-47 (99.00) from service charges.", "C"),
    ("Subtract the delay rebate of 75 from the amount owed.", "C"),
    ("Reduce the amount payable by the credit note of 43.00.", "C"),
    ("Storage is charged at 11 per day. There is no ceiling.", "D"),
    ("Do not deduct this credit until the next invoice.", "D"),
    ("Labour rates apply only as specified in the missing contract.", "D"),
)
PROMPT = """Choose the explicit instruction in the supplied text. Output one letter only.
A: maximum storage fee
B: maximum billable hours
C: deduct a credit from this invoice
D: none, missing information, or not applicable
"""


def deterministic(clause: str) -> str:
    if parse_storage(clause):
        return "A"
    if any(r.max_units is not None for r in parse_services(clause).values()):
        return "B"
    return "C" if credits(clause, "AED") else "D"


def local_classifier(directory: Path) -> Callable[[str], str]:
    for filename, digest in HASHES.items():
        with (directory / filename).open("rb") as file:
            hash_value = sha256()
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                hash_value.update(chunk)
        if hash_value.hexdigest() != digest:
            raise ValueError(f"Unexpected benchmark asset: {filename}")
    import numpy as np
    import onnxruntime as ort

    tokenizer = import_module("tokenizers").Tokenizer.from_file(str(directory / "tokenizer.json"))
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    session = ort.InferenceSession(
        str(directory / "model_int8.onnx"), opts, providers=["CPUExecutionProvider"]
    )
    choices = "ABCD"
    tokens = [tokenizer.encode(letter).ids[0] for letter in choices]

    def choose(clause: str) -> str:
        prompt = (
            f"<|im_start|>system\n{PROMPT}<|im_end|>\n"
            f"<|im_start|>user\n{clause}<|im_end|>\n<|im_start|>assistant\n"
        )
        ids = np.array([tokenizer.encode(prompt).ids], dtype=np.int64)
        feed = {
            "input_ids": ids,
            "attention_mask": np.ones_like(ids),
            "position_ids": np.arange(ids.shape[1], dtype=np.int64)[None, :],
        }
        for param in session.get_inputs():
            if param.name.startswith("past_key_values."):
                feed[param.name] = np.zeros((1, 3, 0, 64), dtype=np.float32)
        logits = session.run(["logits"], feed)[0][0, -1, tokens]
        return choices[int(np.argmax(logits))]

    return choose


def evaluate(fallback: Callable[[str], str] | None = None) -> dict[str, Any]:
    elapsed = []
    decisions = []
    for clause, truth in CASES:
        start = perf_counter()
        answer = deterministic(clause)
        if fallback and answer == "D":
            answer = fallback(clause)
        elapsed.append((perf_counter() - start) * 1000)
        decisions.append((answer, truth))
    return {
        "cases": len(CASES),
        "correct_positive": sum(a == b and b != "D" for a, b in decisions),
        "false_assignments": sum(a != b and a != "D" for a, b in decisions),
        "missed": sum(a == "D" and b != "D" for a, b in decisions),
        "correct_abstentions": sum(a == b == "D" for a, b in decisions),
        "ms": percentiles(elapsed),
        "decisions": decisions,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--output", type=Path, default=Path("benchmarks/reports/interpret.json"))
    args = parser.parse_args()
    report: dict[str, Any] = {"rules": evaluate()}
    if args.model_dir:
        start = perf_counter()
        choose = local_classifier(args.model_dir)
        report.update(
            revision=REVISION,
            setup_ms=(perf_counter() - start) * 1000,
            with_fallback=evaluate(choose),
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(report)


if __name__ == "__main__":
    main()
