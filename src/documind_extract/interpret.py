"""Bounded offline interpretation. Only the child process can import llama.cpp."""

import json
import re
import subprocess
import sys
from collections.abc import Sequence
from contextlib import closing
from decimal import Decimal
from importlib import import_module
from itertools import permutations

from .schemas import StorageProposal, Table
from .validate.common import Item
from .validate.contract import storage, verify_storage
from .validate.rates import NUM, text
from .validate.shipments import Shipments

_ORDERS = list(permutations(("free_days", "daily_rate", "cap")))
_LABELS = dict(zip("ABCDEF", _ORDERS, strict=True))
_TIMEOUT = 15


def candidate(fields: Item, items: Sequence[Item], tables: Sequence[Table]) -> str | None:
    clause = text(fields, "terms_storage")
    currency = text(fields, "currency")
    if (
        not clause
        or not clause.isascii()
        or len(clause) > 320
        or storage(clause)
        or not currency
        or text(fields, "charge_currency").upper() != currency
        or "rate_scope" in fields
        or not re.fullmatch(r"Storage [a-zA-Z0-9 ,.;/-]+", clause, re.I)
        or len(re.findall(NUM, clause)) != 3
        or not re.search(r"\bdays?\b", clause, re.I)
    ):
        return None
    shipments = Shipments(fields, items, tables, currency, Decimal("0.01"), None)
    for row in items:
        if (
            "shipment" in row
            and text(row, "description").lower() == "storage"
            and text(row, "unit").lower() in ("day", "days")
            and "days_held" in shipments.link(row)
            and not row.keys() & {"tax", "net_amount", "discount", "fees"}
        ):
            return clause
    return None


def choose(task: str, clause: str) -> tuple[str | None, str]:
    """Each isolated, offline request returns a single letter or abstains."""
    try:
        child = subprocess.run(
            [sys.executable, "-I", "-m", "documind_extract.interpret", task],
            input=clause.encode("ascii"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=_TIMEOUT,
            check=True,
        )
    except subprocess.TimeoutExpired:
        return None, "local_ai_timeout"
    except (OSError, subprocess.CalledProcessError):
        return None, "local_ai_unavailable"
    choice = child.stdout.decode("ascii", errors="replace").strip()
    return choice, "local_ai_unverified"


def propose(clause: str) -> tuple[StorageProposal | None, str]:
    """Only copy printed literals. A choice cannot invent an amount or operation."""
    choice, status = choose("storage", clause)
    if choice is None:
        return None, status
    if choice in _LABELS:
        try:
            proposal = StorageProposal.model_validate(
                dict(zip(_LABELS[choice], re.findall(NUM, clause), strict=True))
            )
        except ValueError:
            return None, "local_ai_unverified"
        if verify_storage(clause, proposal):
            return proposal, "local_ai_verified"
    return None, "local_ai_unverified"


def _infer(clause: str, task: str) -> str:
    from .local_model import model_path, verified

    path = model_path()
    if not verified(path):
        raise ValueError("No verified local model")
    runtime = import_module("llama_cpp")
    choices = "\n".join(f"{key}: {', '.join(order)}" for key, order in _LABELS.items())
    prompt = (
        "<|im_start|>system\nClassify the three numbers in a storage clause in the order "
        "they appear. free_days means complimentary days, daily_rate is the price per day, "
        "cap is the maximum per shipment. Answer only the matching letter.\n"
        + choices
        + "\nX: missing, unclear, or conditional<|im_end|>\n<|im_start|>user\n"
        + json.dumps({"row": "Storage / day", "clause": clause})
        + "<|im_end|>\n<|im_start|>assistant\n"
    )
    alphabet = "ABCDEFX"
    if task in {"column", "tariff", "condition"}:
        instruction = (
            "Select the column that represents the requested field of an invoice charge. "
            "Use the headings and column types. "
            if task == "column"
            else "Choose the meaning of the supplied billing clause from the listed categories. "
        )
        prompt = (
            "<|im_start|>system\n"
            + instruction
            + "Return only the matching letter. If unclear, output X.<|im_end|>\n"
            "<|im_start|>user\n" + clause + "<|im_end|>\n<|im_start|>assistant\n"
        )
        alphabet = "ABCDEFGHX"
    grammar = runtime.LlamaGrammar.from_string(f"root ::= [{alphabet}]", verbose=False)
    with closing(
        runtime.Llama(
            model_path=str(path),
            n_ctx=768,
            n_threads=2,
            n_batch=128,
            n_ubatch=128,
            n_gpu_layers=-1 if sys.platform == "darwin" else 0,
            verbose=False,
        )
    ) as model:
        response = model.create_completion(
            prompt=prompt, temperature=0, max_tokens=1, grammar=grammar
        )
        return str(response["choices"][0]["text"])


if __name__ == "__main__":
    print(_infer(sys.stdin.buffer.read(1024).decode("ascii"), sys.argv[1]))
