"""Link explicit identifiers across tables. Never guess between two reference rows."""

import re
from collections import defaultdict
from collections.abc import Iterator, Sequence

from ..schemas import CellRef, Span, Table, TableLink

_NAMES = {
    "awb": "air_waybill",
    "master awb": "air_waybill",
    "awb no": "air_waybill",
    "air waybill": "air_waybill",
    "waybill": "air_waybill",
    "waybill no": "air_waybill",
    "master air waybill": "air_waybill",
    "ref": "reference",
    "reference no": "reference",
}


def name(label: str) -> str:
    label = re.sub(r"\s*\([A-Z]{3}\)$", "", label.strip())
    label = " ".join(re.findall(r"[a-z0-9]+", label.casefold()))
    return _NAMES.get(label, label.replace(" ", "_"))


def identifier(key: str, value: str) -> str:
    if key == "air_waybill":
        return re.sub("[- ]", "", value) if re.fullmatch(r"\d{3}[- ]?\d{8}", value) else ""
    return value.strip() if re.fullmatch(r"[\w./-]{2,64}", value.strip()) else ""


def references(tables: Sequence[Table]) -> Iterator[tuple[str, str, CellRef]]:
    for i, table in enumerate(tables):
        for j, header in enumerate(table.headers):
            key = name(header.raw)
            if key not in ("air_waybill", "reference", "id", "sku") and not key.endswith(
                ("_id", "_ref", "_number", "_code")
            ):
                continue
            for n, row in enumerate(table.rows):
                if (c := row[j]) and (key_value := identifier(key, c.raw)):
                    yield key, key_value, CellRef(table=i, row=n, column=j)


def link_tables(tables: Sequence[Table]) -> tuple[TableLink, ...]:
    if len(tables) < 2:
        return ()
    index: dict[tuple[str, str], list[CellRef]] = defaultdict(list)
    for key, value, ref in references(tables):
        index[key, value].append(ref)
    links: list[TableLink] = []
    for refs in index.values():
        targets = [r for r in refs if tables[r.table].role == "reference"]
        if not targets and len(refs) == 2:
            targets = refs[:1]
        if len(targets) == 1:
            target = targets[0]
            links.extend(
                TableLink(source=r, target=target) for r in refs if r.table != target.table
            )
    return tuple(links)


def reference_rows(tables: Sequence[Table], key: str) -> dict[str, dict[str, Span]]:
    index: dict[str, dict[str, Span]] = {}
    for column, value, ref in references(tables):
        table = tables[ref.table]
        if key != column or table.role != "reference":
            continue
        if value in index:
            index[value] = {}
            continue
        index[value] = {
            name(h.raw): c for h, c in zip(table.headers, table.rows[ref.row], strict=True) if c
        }
    return index
