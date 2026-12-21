"""M13 synthetic comparison. Requires psutil. Never reads a user document."""

import json
import threading
from importlib import import_module
from statistics import median
from time import perf_counter
from typing import Literal

from documind_extract import DocumentScanner

from .run import percentiles
from .shipment_samples import shipment_invoice

# Expected failures are independent of the generated invoice observations.
_CASES = (
    ("alternate rate first", "14.00 daily after 1 free day, capped at 42.00 per AWB.", False, True),
    (
        "alternate capped",
        "The first 1 free day before 14.00 per day with a ceiling of 42.00 per AWB.",
        False,
        True,
    ),
    (
        "alternate clean",
        "First 1 complimentary day, then 14.00/day limited to 42.00 per shipment.",
        True,
        False,
    ),
    (
        "alternate exception",
        "First 1 free day then 14.00/day limited to 42.00 per AWB for exports.",
        True,
        False,
    ),
    ("ordinary", None, False, True),
    ("clean", None, True, False),
    ("allowance first", "1 day complimentary, 14.00 per day, cap 42.00 per shipment.", False, True),
    ("rate first", "14.00/day, first 1 day free, ceiling 42.00 per AWB.", False, True),
    ("ceiling first", "Maximum 42.00 per shipment. 1 day included. 14.00 daily.", False, True),
    (
        "continuous",
        "1 complimentary day followed by 14.00/day up to 42.00 per shipment.",
        False,
        True,
    ),
    ("continuous clean", "First 1 free day then 14.00 daily capped at 42.00 per AWB.", True, False),
    ("clean variant", "1 day included, 14.00 per day, limit 42.00 per shipment.", True, False),
    (
        "exception",
        "1 day free, 14.00 per day, cap 42.00 per shipment except perishables.",
        True,
        False,
    ),
    (
        "unclear reference",
        "1 complimentary day followed by 14.00/day up to 42.00 per AWB.",
        True,
        False,
    ),
)


def run(mode: Literal["auto", "off"]) -> dict[str, object]:
    psutil = import_module("psutil")
    process = psutil.Process()
    peak = 0
    stop = threading.Event()

    def sample() -> None:
        nonlocal peak
        while not stop.is_set():
            try:
                rss = process.memory_info().rss + sum(
                    c.memory_info().rss for c in process.children(recursive=True)
                )
                peak = max(peak, rss)
            except psutil.NoSuchProcess:
                pass
            stop.wait(0.01)

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    elapsed = []
    routed_ms = []
    missed = []
    false = []
    routed = verified = unavailable = timeouts = 0
    try:
        for name, clause, clean, error in _CASES:
            pdf = shipment_invoice(
                *([clause] if clause else []),
                clean=clean,
                reverse=not name.startswith("alternate"),
                alternate=name.startswith("alternate"),
                repeated=name == "unclear reference",
            )
            start = perf_counter()
            result = DocumentScanner(ai=mode).scan(pdf)
            elapsed.append((perf_counter() - start) * 1000)
            if "local_ai" in result.timings_ms:
                routed_ms.append(elapsed[-1])
            routed += int("local_ai" in result.timings_ms)
            verified += int(result.storage_proposal is not None)
            timeouts += int("local_ai_timeout" in result.warnings)
            unavailable += int("local_ai_unavailable" in result.warnings)
            failures = {c.id: c.calculation.expected for c in result.checks if c.calculation}
            expected = {"item_2_storage_charge": "42.00"} if error else {}
            if expected.items() - failures.items():
                missed.append(name)
            if failures.items() - expected.items():
                false.append(name)
    finally:
        stop.set()
        sampler.join()
    return {
        "ai": mode,
        "documents": len(_CASES),
        "missed": missed,
        "false_alarms": false,
        "routed": routed,
        "verified": verified,
        "unavailable": unavailable,
        "timeouts": timeouts,
        "routed_latency_ms": percentiles(routed_ms),
        "median_routed_ms": round(median(routed_ms), 1) if routed_ms else None,
        "median_ms": round(median(elapsed), 1),
        "total_ms": round(sum(elapsed), 1),
        "peak_rss_mib": round(peak / 1024**2, 1),
    }


if __name__ == "__main__":
    print(json.dumps([run("off"), run("auto")], indent=2))
