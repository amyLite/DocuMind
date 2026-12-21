"""Small, offline role classifier. The index contains synthetic examples only.

Compare bags of words to class centroids using inverse document frequency.
A novel combination can match without a whole-phrase alias. Do not drop
unseen modifiers, choose between near ties or keep user text in a global cache.
"""

import math
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

# Examples describe roles, independently of the supplier or table order.
_EXAMPLES = {
    "lot": ("lot id", "batch number", "shipment lot reference", "lot identifier", "batch code"),
    "period": (
        "service period",
        "billing cycle",
        "invoice cycle",
        "period of service",
        "charge period",
        "billing month",
        "service month",
    ),
    "pricing": (
        "agreed rates",
        "contract pricing",
        "negotiated terms",
        "commercial rates",
        "pricing schedule",
        "agreed charges",
        "contractual pricing",
        "negotiated charges",
        "applicable tariff",
        "commercial pricing",
    ),
    "payment": (
        "advance received",
        "payment applied",
        "deposit received",
        "advance deducted",
        "deposit applied",
        "prepayment deducted",
    ),
    "quantity": (
        "units billed",
        "item count",
        "quantity supplied",
        "units supplied",
        "quantity billed",
        "invoiced quantity",
    ),
    "unit_price": ("price per unit", "unit rate", "rate per item", "cost per unit"),
    "amount": (
        "line value",
        "extended cost",
        "item total",
        "extended amount",
        "line charge",
        "item amount",
        "charge value",
    ),
    "description": (
        "work description",
        "service details",
        "item description",
        "work performed",
        "service provided",
    ),
    "other": (
        "payment terms",
        "payment period",
        "invoice number",
        "account number",
        "previous period",
        "due month",
        "billing address",
        "draft pricing",
        "estimated charges",
        "quote reference",
        "advance due",
        "minimum charge",
        "commercial invoice",
        "tax amount",
        "unit code",
        "invoice total",
    ),
}


@dataclass(frozen=True)
class Prediction:
    role: str
    similarity: float
    margin: float


def _train() -> tuple[dict[str, float], dict[str, dict[str, float]]]:
    counts = {role: Counter(" ".join(samples).split()) for role, samples in _EXAMPLES.items()}
    frequency = Counter(word for words in counts.values() for word in words)
    idf = {word: 1 + math.log(len(counts) / n) for word, n in frequency.items()}
    index: dict[str, dict[str, float]] = {}
    for role, words in counts.items():
        vector = {word: math.sqrt(n) * idf[word] for word, n in words.items()}
        norm = math.sqrt(sum(v * v for v in vector.values()))
        for word, weight in vector.items():
            index.setdefault(word, {})[role] = weight / norm
    return idf, index


_IDF, _INDEX = _train()


# Modifiers alone ("billing service", "invoice charge") do not name a role.
# Payment evidence needs a completed action as well as a payment noun.
_HEADS = {
    "period": {"period", "cycle", "month"},
    "lot": {"lot", "batch"},
    "pricing": {"pricing", "terms", "rates", "tariff", "charges"},
    "payment": {"payment", "deposit", "advance", "prepayment"},
    "quantity": {"units", "count", "quantity"},
    "unit_price": {"cost", "price", "rate"},
    "amount": {"amount", "total", "value", "cost", "charge"},
    "description": {"description", "details", "performed", "provided"},
}


def predict(label: str) -> Prediction | None:
    if not 3 <= len(label) <= 54 or not re.fullmatch(r"[a-zA-Z]+(?:[ _-][a-zA-Z]+){1,4}", label):
        return None
    words = re.split("[ _-]", label.lower())
    if len(set(words)) != len(words) or any(w not in _INDEX for w in words):
        return None
    scores: dict[str, float] = defaultdict(float)
    norm = math.sqrt(sum(_IDF[w] ** 2 for w in words))
    for word in words:
        for role, weight in _INDEX[word].items():
            scores[role] += weight * _IDF[word] / norm
    best, *rest = sorted(scores.items(), key=lambda item: -item[1])[:2]
    role, score = best
    margin = score - (rest[0][1] if rest else 0.0)
    if role == "other" or any(role not in _INDEX[w] for w in words):
        return None
    if not _HEADS[role].intersection(words):
        return None
    if role == "payment" and words[-1] not in {"applied", "received", "deducted"}:
        return None
    if score < 0.31 or margin < 0.09:
        return None
    return Prediction(role, score, margin)
