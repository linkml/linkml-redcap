"""Check a REDCap data dictionary against the rules REDCap enforces on import.

The permitted field types, validation types and name patterns are read from the
data dictionary schema. The checks here are the ones a per-field schema cannot
express: ordering, uniqueness and the dependencies between columns.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import TextIO

from linkml_redcap.data_dictionary.io import (
    columns,
    parse_choices,
    read_data_dictionary,
    read_header,
)

CHOICE_TYPES = ("dropdown", "radio", "checkbox")
MAX_NAME_LENGTH = 100
CHECKBOX_SEP = "___"

__all__ = ["validate_data_dictionary"]


def _vocabulary() -> tuple[dict[str, set[str]], dict[str, re.Pattern[str]], set[str]]:
    from linkml_redcap.data_dictionary import schema_view

    view = schema_view()
    attributes = view.get_class("Field").attributes
    enums = {
        name: set(view.get_enum(attribute.range).permissible_values)
        for name, attribute in attributes.items()
        if attribute.range in view.all_enums()
    }
    patterns = {
        name: re.compile(attribute.pattern)
        for name, attribute in attributes.items()
        if attribute.pattern
    }
    required = {name for name, attribute in attributes.items() if attribute.required}
    return enums, patterns, required


def _check_field(
    field: Mapping[str, str],
    enums: dict[str, set[str]],
    patterns: dict[str, re.Pattern[str]],
    required: set[str],
) -> list[str]:
    errors = [f"'{name}' is required" for name in sorted(required) if not field.get(name)]
    for name, pattern in patterns.items():
        if field.get(name) and not pattern.fullmatch(field[name]):
            errors.append(f"'{name}' value {field[name]!r} is not a valid REDCap name")
    field_type = field.get("field_type", "")
    validation = "text_validation_type_or_show_slider_number"
    for name, permitted in enums.items():
        value = field.get(name)
        slider_number = name == validation and field_type == "slider" and value == "number"
        if value and value not in permitted and not slider_number:
            errors.append(f"'{name}' value {value!r} is not one of {sorted(permitted)}")

    name = field.get("variable_field_name", "")
    if len(name) > MAX_NAME_LENGTH:
        errors.append(f"the variable name exceeds {MAX_NAME_LENGTH} characters")
    if CHECKBOX_SEP in name:
        errors.append(f"the variable name contains {CHECKBOX_SEP!r}, reserved for checkboxes")

    choices = field.get("choices_calculations_slider_labels", "")
    if field_type in CHOICE_TYPES:
        pairs = parse_choices(choices)
        codes = [code for code, _ in pairs]
        if not pairs:
            errors.append(f"a {field_type} field needs choices")
        if any(not code or not label for code, label in pairs):
            errors.append("each choice needs the form 'code, label'")
        if len(codes) != len(set(codes)):
            errors.append("choice codes are not unique")
    elif field_type == "calc" and not choices:
        errors.append("a calc field needs a calculation")
    elif field_type == "slider" and choices.count("|") > 2:
        errors.append("a slider takes at most three labels")

    if field.get(validation) == "autocomplete":
        if field_type != "dropdown":
            errors.append("only a dropdown can be an autocomplete field")
    elif field.get(validation) and field_type not in ("text", "slider"):
        errors.append(f"a {field_type} field cannot have a validation type")
    if (field.get("text_validation_min") or field.get("text_validation_max")) and not (
        field.get(validation)
    ):
        errors.append("a validation range needs a validation type")
    return errors


def _check_matrix(fields: list[Mapping[str, str]]) -> list[str]:
    errors = []
    closed: set[str] = set()
    previous = None
    members: dict[str, Mapping[str, str]] = {}
    for field in fields:
        group = field.get("matrix_group_name")
        if group != previous and previous:
            closed.add(previous)
        if group:
            name = field.get("variable_field_name", "?")
            if group in closed:
                errors.append(f"{name}: matrix group {group!r} is not contiguous")
            first = members.setdefault(group, field)
            same = ("field_type", "choices_calculations_slider_labels")
            if any(first.get(key) != field.get(key) for key in same):
                errors.append(f"{name}: differs in type or choices from matrix group {group!r}")
            if field.get("field_type") not in ("radio", "checkbox"):
                errors.append(f"{name}: a matrix field must be radio or checkbox")
        previous = group
    return errors


def validate_data_dictionary(
    source: str | Path | TextIO | Iterable[Mapping[str, str]],
) -> list[str]:
    """Return the problems REDCap would reject or miss-import; empty when valid.

    Accepts a CSV path or handle, or fields as returned by
    ``read_data_dictionary``. The header row is checked only for a CSV.
    """
    errors: list[str] = []
    if isinstance(source, (str, Path)) or hasattr(source, "read"):
        text = source.read() if hasattr(source, "read") else Path(source).read_text("utf-8-sig")
        header = read_header(io.StringIO(text))
        fields = read_data_dictionary(io.StringIO(text))
        errors += [
            f"header: column {index} is {found!r}, REDCap exports {wanted!r}"
            for index, (found, wanted) in enumerate(
                zip(header, columns().values(), strict=False), start=1
            )
            if found != wanted
        ]
    else:
        fields = [dict(field) for field in source]

    if not fields:
        return [*errors, "the data dictionary has no fields"]
    if fields[0].get("field_type") != "text":
        errors.append(
            f"{fields[0].get('variable_field_name', '?')}: the first field is the record "
            "identifier and must be a text field"
        )

    enums, patterns, required = _vocabulary()
    seen: set[str] = set()
    closed_forms: set[str] = set()
    forms: list[str] = []
    for field in fields:
        name = field.get("variable_field_name", "?")
        errors += [
            f"{name}: {problem}" for problem in _check_field(field, enums, patterns, required)
        ]
        if name in seen:
            errors.append(f"{name}: the variable name is used more than once")
        seen.add(name)
        form = field.get("form_name", "")
        if forms and form != forms[-1]:
            closed_forms.add(forms[-1])
        if form in closed_forms:
            errors.append(f"{name}: the fields of form {form!r} are not contiguous")
        if form and (not forms or form != forms[-1]):
            forms.append(form)
    errors += [
        f"{form}_complete: reserved by REDCap for the status of form {form!r}"
        for form in dict.fromkeys(forms)
        if f"{form}_complete" in seen
    ]
    return errors + _check_matrix(fields)
