"""Read and write REDCap data dictionary CSV files.

A dictionary is handled as a list of fields, one ``dict`` per row, keyed by the
attribute names of ``Field`` in the data dictionary schema. Empty cells are
left out, so a field holds only what it sets. Column names and their order are
read from the schema, never restated here.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import TextIO

Field = dict[str, str]
Source = str | Path | TextIO

CHOICE_SEP = "|"

__all__ = [
    "Field",
    "columns",
    "format_choices",
    "parse_choices",
    "read_data_dictionary",
    "read_header",
    "write_data_dictionary",
]


@lru_cache(maxsize=1)
def columns() -> dict[str, str]:
    """Return ``{attribute name: CSV header}`` in REDCap's column order."""
    from linkml_redcap.data_dictionary import schema_view

    attributes = schema_view().get_class("Field").attributes
    return {name: attribute.title for name, attribute in attributes.items()}


def _rows(source: Source) -> list[list[str]]:
    if isinstance(source, (str, Path)):
        with open(source, encoding="utf-8-sig", newline="") as handle:
            return list(csv.reader(handle))
    return list(csv.reader(source))


def read_header(source: Source) -> list[str]:
    """Return the header row of a data dictionary CSV as written in the file."""
    rows = _rows(source)
    return rows[0] if rows else []


def read_data_dictionary(source: Source) -> list[Field]:
    """Read a data dictionary CSV into a list of fields.

    Columns are taken by position, as REDCap does on import, so a file with
    relabelled headers still loads. A file whose column count differs from the
    schema is rejected.
    """
    rows = _rows(source)
    names = list(columns())
    if not rows:
        raise ValueError("the data dictionary is empty")
    if len(rows[0]) != len(names):
        raise ValueError(
            f"a data dictionary has {len(names)} columns, this file has {len(rows[0])}"
        )
    return [
        {name: cell for name, cell in zip(names, row, strict=False) if cell != ""}
        for row in rows[1:]
        if any(row)
    ]


def write_data_dictionary(fields: Iterable[Mapping[str, str]], target: Source) -> None:
    """Write fields as a data dictionary CSV that REDCap imports as is."""
    header = columns()
    lines = [list(header.values())]
    for field in fields:
        unknown = sorted(set(field) - set(header))
        if unknown:
            raise ValueError(
                f"field {field.get('variable_field_name', '?')!r} has unknown "
                f"attribute(s): {', '.join(unknown)}"
            )
        lines.append([str(field.get(name, "")) for name in header])
    if isinstance(target, (str, Path)):
        with open(target, "w", encoding="utf-8", newline="") as handle:
            csv.writer(handle, lineterminator="\n").writerows(lines)
    else:
        csv.writer(target, lineterminator="\n").writerows(lines)


def dumps(fields: Iterable[Mapping[str, str]]) -> str:
    """Return the data dictionary CSV as text."""
    buffer = io.StringIO()
    write_data_dictionary(fields, buffer)
    return buffer.getvalue()


def parse_choices(text: str) -> list[tuple[str, str]]:
    """Split ``"1, Yes | 2, No"`` into ``[("1", "Yes"), ("2", "No")]``."""
    choices = []
    for part in text.split(CHOICE_SEP):
        if not part.strip():
            continue
        code, _, label = part.partition(",")
        choices.append((code.strip(), label.strip()))
    return choices


def format_choices(choices: Iterable[tuple[str, str]]) -> str:
    """Join ``(code, label)`` pairs into REDCap's choices cell."""
    return f" {CHOICE_SEP} ".join(f"{code}, {label}" for code, label in choices)
