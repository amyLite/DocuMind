"""Synthetic annotations calculated separately from PDF layout generation."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Gold:
    rows: tuple[tuple[str, str, str, str], ...]
    issues: tuple[tuple[str, str, str], ...] = ()
    corrected: str | None = None
    condition: bool = False
    gap: bool = False


DESIGN = (
    ("Illustration", "3", "80.00", "260.00"),
    ("Typesetting", "2", "50.00", "100.00"),
    ("Proofing", "4", "30.00", "120.00"),
)
PRINT = (
    ("Catalogues", "80", "3.00", "260.00"),
    ("Booklets", "50", "2.00", "100.00"),
    ("Posters", "20", "6.00", "120.00"),
)
CONSULT = (
    ("Advisory hours", "3", "80.00", "240.00"),
    ("Site visits", "2", "50.00", "100.00"),
    ("Report copies", "4", "30.00", "120.00"),
)
GOLD = {
    "design": Gold(DESIGN, (("Illustration", "260.00", "240.00"),)),
    "printing": Gold(PRINT, (("Catalogues", "260.00", "240.00"),)),
    "clean": Gold((("Catalogues", "80", "3.00", "240.00"), *PRINT[1:])),
    "consulting": Gold(CONSULT, (("Advisory hours", "240.00", "160.00"),), "380.00", True),
    "missing": Gold(CONSULT, condition=True, gap=True),
    "note": Gold(CONSULT),
    "restricted": Gold(CONSULT, condition=True, gap=True),
    "expired": Gold(CONSULT, condition=True, gap=True),
    "net": Gold((("Advisory hours", "3", "80.00", "160.00"), *CONSULT[1:]), condition=True),
    "split": Gold(
        (
            ("Advisory hours", "1", "80.00", "80.00"),
            ("Advisory hours", "2", "80.00", "160.00"),
            *CONSULT[1:],
        ),
        (("condition_1__group", "240.00", "160.00"),),
        "380.00",
        True,
    ),
    "alias": Gold(PRINT, (("Catalogues", "260.00", "240.00"),)),
    "idiom": Gold(CONSULT, (("Advisory hours", "240.00", "160.00"),), "380.00", True),
    "translation": Gold(
        (
            ("Manual", "15", "8.00", "120.00"),
            ("Guide", "9", "5.00", "50.00"),
            ("Handbook", "6", "12.00", "72.00"),
        ),
        (("Guide", "50.00", "45.00"),),
    ),
    "rental": Gold(
        (("Pump days", "4", "35.00", "140.00"), ("Delivery", "1", "20.00", "20.00")),
        (("Pump days", "140.00", "105.00"),),
        "125.00",
        True,
    ),
}
