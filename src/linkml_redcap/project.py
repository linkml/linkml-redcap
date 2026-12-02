"""Project schemas: the LinkML schema of one REDCap project and its data dictionary.

A project schema specialises the record envelope. Its root class descends from
``StructuredRecord``; every class nested under the root is a non-repeating
instrument, every class nested under the root's repeated element a repeating
one, and the slots of an instrument class are its fields.

``schema_to_data_dictionary`` and ``data_dictionary_to_schema`` convert between
that schema and REDCap's data dictionary. A data dictionary column is taken from
the slot annotation ``redcap_<column>`` when one is set and is otherwise derived
from the LinkML definition (title, range, enum, ``required``), so a schema only
annotates what LinkML cannot say.
"""

from __future__ import annotations

import re
import warnings
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from linkml_runtime.linkml_model import SlotDefinition
from linkml_runtime.utils.schemaview import SchemaView

from linkml_redcap._importmap import importmap
from linkml_redcap.data_dictionary.io import Field, columns, format_choices, parse_choices

ANNOTATION_PREFIX = "redcap_"
FORM_ANNOTATION = "redcap_form_name"
REPEATED_KEY = "repeated_elements"
RECORD_ID = "record_id"
COMPLETE_SUFFIX = "_complete"
RECORD_SCHEMA = "https://w3id.org/linkml/redcap-record"

CHOICES = "choices_calculations_slider_labels"
VALIDATION = "text_validation_type_or_show_slider_number"
CHOICE_TYPES = ("dropdown", "radio", "checkbox")
NO_DATA_TYPES = ("descriptive",)

_VALIDATION_BY_RANGE = {
    "redcap_date": "date_ymd",
    "date": "date_ymd",
    "redcap_datetime": "datetime_ymd",
    "datetime": "datetime_ymd",
    "redcap_time": "time",
    "time": "time",
    "redcap_email": "email",
    "redcap_integer": "integer",
    "integer": "integer",
    "redcap_number": "number",
    "float": "number",
    "double": "number",
    "decimal": "number",
}
_RANGE_BY_VALIDATION = {
    "date_ymd": "redcap_date",
    "datetime_ymd": "redcap_datetime",
    "time": "redcap_time",
    "email": "redcap_email",
    "integer": "integer",
    "number": "float",
}
_TYPE_BY_ENUM = {"YesNo": "yesno", "TrueFalse": "truefalse"}

__all__ = [
    "Instrument",
    "data_dictionary_to_schema",
    "event_rows",
    "instruments",
    "load_schema",
    "merge_events",
    "root_class",
    "schema_to_data_dictionary",
]


@dataclass(frozen=True)
class Instrument:
    """One REDCap instrument as a project schema declares it.

    Attributes:
        form: REDCap form name.
        class_name: the LinkML class holding the instrument's fields.
        key: name of the slot that nests the instrument in a record.
        repeating: whether the schema nests it under the repeated element.
        slots: every field in data dictionary order, descriptive ones included.
        fields: the fields that carry data.
    """

    form: str
    class_name: str
    key: str
    repeating: bool
    slots: tuple[str, ...]
    fields: tuple[str, ...]


@cache
def load_schema(path: str | Path, merged: bool = False) -> SchemaView:
    """Load a project schema, resolving linkml-redcap imports from this package.

    With ``merged=True`` every import is folded into one self-contained schema,
    which the LinkML validator and generators need to run without the network.
    """
    view = SchemaView(str(path), importmap=importmap())
    if merged:
        view.merge_imports()
        view.schema.imports = []
    return view


def root_class(view: SchemaView) -> str:
    """Return the name of the schema's single ``tree_root`` class."""
    roots = [name for name, cls in view.all_classes().items() if cls.tree_root]
    if len(roots) != 1:
        raise ValueError(f"expected exactly one tree_root class, found {roots}")
    return roots[0]


def _annotation(element: Any, tag: str) -> str | None:
    annotations = getattr(element, "annotations", None) or {}
    if tag not in annotations:
        return None
    value = annotations[tag].value
    return "" if value is None else str(value)


def _snake(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()


def _camel(name: str) -> str:
    return "".join(part.capitalize() for part in re.split(r"[^A-Za-z0-9]+", name) if part)


def instruments(view: SchemaView) -> list[Instrument]:
    """Return the instruments of a project schema in data dictionary order.

    Order follows ``rank`` on the nesting slot, then declaration order with the
    root's instruments before the repeating ones.
    """
    root = root_class(view)
    classes = view.all_classes()
    owners = [(root, False)]
    if REPEATED_KEY in {slot.name for slot in view.class_induced_slots(root)}:
        owners.append((view.induced_slot(REPEATED_KEY, root).range, True))

    found: list[tuple[tuple[int, int], Instrument]] = []
    for owner, repeating in owners:
        for slot in view.class_induced_slots(owner):
            if slot.name == REPEATED_KEY or slot.range not in classes:
                continue
            members = view.class_induced_slots(slot.range)
            names = [member.name for member in members]
            complete = [name for name in names if name.endswith(COMPLETE_SUFFIX)]
            form = _annotation(classes[slot.range], FORM_ANNOTATION) or (
                complete[0][: -len(COMPLETE_SUFFIX)] if len(complete) == 1 else _snake(slot.range)
            )
            slots = tuple(name for name in names if name != f"{form}{COMPLETE_SUFFIX}")
            data = tuple(
                member.name
                for member in members
                if member.name in slots and _field_type(view, member) not in NO_DATA_TYPES
            )
            order = (slot.rank if slot.rank is not None else 10**6, len(found))
            found.append((order, Instrument(form, slot.range, slot.name, repeating, slots, data)))
    return [instrument for _, instrument in sorted(found, key=lambda item: item[0])]


def _field_type(view: SchemaView, slot: SlotDefinition) -> str:
    explicit = _annotation(slot, f"{ANNOTATION_PREFIX}field_type")
    if explicit is not None:
        return explicit
    if slot.range in _TYPE_BY_ENUM:
        return _TYPE_BY_ENUM[slot.range]
    if slot.range == "boolean":
        return "yesno"
    if slot.range in view.all_enums():
        return "checkbox" if slot.multivalued else "dropdown"
    return "text"


def _derive(view: SchemaView, slot: SlotDefinition, form: str) -> Field:
    field_type = _field_type(view, slot)
    row: dict[str, str] = {
        "variable_field_name": slot.name,
        "form_name": form,
        "field_type": field_type,
        "field_label": slot.title or slot.name,
    }
    if field_type in CHOICE_TYPES and slot.range in view.all_enums():
        values = view.get_enum(slot.range).permissible_values
        row[CHOICES] = format_choices(
            (code, value.title or value.description or code)
            for code, value in values.items()
            if code != ""
        )
    if field_type == "text" and slot.range in _VALIDATION_BY_RANGE:
        row[VALIDATION] = _VALIDATION_BY_RANGE[slot.range]
    if slot.minimum_value is not None:
        row["text_validation_min"] = str(slot.minimum_value)
    if slot.maximum_value is not None:
        row["text_validation_max"] = str(slot.maximum_value)
    if slot.required:
        row["required_field"] = "y"

    for column in columns():
        explicit = _annotation(slot, f"{ANNOTATION_PREFIX}{column}")
        if explicit is not None:
            row[column] = explicit
    return {column: row[column] for column in columns() if row.get(column)}


def schema_to_data_dictionary(view: SchemaView) -> list[Field]:
    """Return the data dictionary a project schema describes.

    The record identifier comes first, in the first instrument, as REDCap
    requires. ``<form>_complete`` slots are skipped: REDCap creates them itself.
    """
    found = instruments(view)
    if not found:
        raise ValueError("the schema declares no instruments")
    root = root_class(view)
    fields = [_derive(view, view.induced_slot(RECORD_ID, root), found[0].form)]
    for instrument in found:
        for name in instrument.slots:
            if name != RECORD_ID:
                fields.append(
                    _derive(view, view.induced_slot(name, instrument.class_name), instrument.form)
                )
    return fields


def _slot_for(field: Mapping[str, str], enums: dict[str, dict[str, Any]]) -> dict[str, Any]:
    field_type = field.get("field_type", "text")
    slot: dict[str, Any] = {}
    if field.get("field_label"):
        slot["title"] = field["field_label"]
    if field_type in ("yesno", "truefalse"):
        slot["range"] = "YesNo" if field_type == "yesno" else "TrueFalse"
    elif field_type in CHOICE_TYPES and field.get(CHOICES):
        choices = field[CHOICES]
        if choices not in enums:
            enums[choices] = {
                "name": f"{_camel(field['variable_field_name'])}Choices",
                "permissible_values": {
                    code: {"title": label} for code, label in parse_choices(choices)
                },
            }
        slot["range"] = enums[choices]["name"]
        if field_type == "checkbox":
            slot["multivalued"] = True
    elif field_type == "text":
        slot["range"] = _RANGE_BY_VALIDATION.get(field.get(VALIDATION, ""), "string")
    else:
        slot["range"] = "string"
    return slot


def data_dictionary_to_schema(
    fields: Iterable[Mapping[str, str]],
    *,
    name: str,
    schema_id: str | None = None,
    repeating: Iterable[str] = (),
) -> dict[str, Any]:
    """Build a project schema from a data dictionary.

    Each instrument becomes a class and each field a slot. Choice lists become
    enums, validated text fields get typed ranges, and whatever LinkML cannot
    express is kept as ``redcap_<column>`` annotations, so that
    ``schema_to_data_dictionary`` returns the dictionary it started from.

    Args:
        fields: the dictionary, as returned by ``read_data_dictionary``.
        name: schema name; a valid LinkML name such as ``my_registry``.
        schema_id: schema URI. Defaults to ``https://example.org/<name>``.
        repeating: forms set up as repeating instruments in the project. A data
            dictionary does not record this.

    Returns:
        The schema as a plain mapping, ready for ``yaml.safe_dump``.
    """
    fields = [dict(field) for field in fields]
    if not fields:
        raise ValueError("the data dictionary has no fields")
    repeating = set(repeating)
    schema_id = schema_id or f"https://example.org/{name}"

    forms: dict[str, list[dict[str, str]]] = {}
    for field in fields:
        forms.setdefault(field["form_name"], []).append(field)
    unknown = sorted(repeating - set(forms))
    if unknown:
        raise ValueError(f"repeating form(s) not in the data dictionary: {', '.join(unknown)}")

    record_id = fields[0]["variable_field_name"]
    element = f"{_camel(name)}RepeatedElement"
    enums: dict[str, dict[str, Any]] = {}
    slots: dict[str, Any] = {}
    classes: dict[str, Any] = {
        "Record": {"is_a": "StructuredRecord", "tree_root": True, "slots": []},
    }
    if repeating:
        classes["Record"]["slot_usage"] = {REPEATED_KEY: {"range": element}}
        classes[element] = {"is_a": "RepeatedElement", "slots": []}

    natural = [form for form in forms if form not in repeating] + [
        form for form in forms if form in repeating
    ]
    ranked = natural != list(forms)
    for position, (form, members) in enumerate(forms.items(), start=1):
        class_name = _camel(form)
        complete = f"{form}{COMPLETE_SUFFIX}"
        names = [m["variable_field_name"] for m in members if m["variable_field_name"] != record_id]
        classes[class_name] = {
            "annotations": {FORM_ANNOTATION: form},
            "slots": [*names, complete],
        }
        slots[form] = {"range": class_name, **({"rank": position} if ranked else {})}
        slots[complete] = {"range": "FormCompleteStatus"}
        classes[element if form in repeating else "Record"]["slots"].append(form)
        for member in members:
            if member["variable_field_name"] != record_id:
                slots[member["variable_field_name"]] = _slot_for(member, enums)

    schema: dict[str, Any] = {
        "id": schema_id,
        "name": name,
        "prefixes": {"linkml": "https://w3id.org/linkml/", name: f"{schema_id.rstrip('/')}/"},
        "default_prefix": name,
        "default_range": "string",
        "imports": ["linkml:types", RECORD_SCHEMA],
        "classes": classes,
        "slots": slots,
        "enums": {enum.pop("name"): enum for enum in enums.values()},
    }
    if not schema["enums"]:
        del schema["enums"]

    record_usage = _slot_for(fields[0], enums)
    record_usage.pop("range", None)
    if record_id != RECORD_ID:
        raise ValueError(
            f"the record identifier is {record_id!r}; the record envelope requires {RECORD_ID!r}"
        )
    classes["Record"].setdefault("slot_usage", {})[RECORD_ID] = record_usage

    import yaml

    view = SchemaView(yaml.safe_dump(schema, sort_keys=False), importmap=importmap())
    derived = {row["variable_field_name"]: row for row in schema_to_data_dictionary(view)}
    for field in fields:
        target = (
            classes["Record"]["slot_usage"][RECORD_ID]
            if field["variable_field_name"] == RECORD_ID
            else slots[field["variable_field_name"]]
        )
        guess = derived[field["variable_field_name"]]
        differing = {
            f"{ANNOTATION_PREFIX}{column}": field.get(column, "")
            for column in columns()
            if field.get(column, "") != guess.get(column, "")
        }
        if differing:
            target["annotations"] = differing
    return schema


EVENT_KEY = "redcap_event_name"
REPEATED_KEY = "repeated_elements"
REPEAT_KEYS = ("redcap_repeat_instrument", "redcap_repeat_instance")
_EMPTY = ("", None)


def merge_events(
    rows: Iterable[Mapping[str, Any]], instruments: Iterable[Instrument]
) -> list[Mapping[str, Any]]:
    """Prepare a longitudinal export for one record per individual.

    An instrument the schema declares repeating contributes one repeated
    element per event it is filled in. Any other instrument fills its block
    once; when a project schedules it in several events, the latest event
    fills the block and the earlier ones are kept as repeated elements, with a
    warning that the schema should declare the instrument repeating.
    """
    rows = list(rows)
    instruments = tuple(instruments)
    if not any(row.get(EVENT_KEY) for row in rows):
        return rows
    merged: list[Mapping[str, Any]] = []
    base: dict[Any, dict[str, Any]] = {}
    entries: dict[tuple, list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("redcap_repeat_instrument") not in _EMPTY:
            merged.append(row)
            continue
        record_id = row["record_id"]
        if record_id not in base:
            base[record_id] = dict.fromkeys(row, "") | {"record_id": record_id}
            base[record_id].pop(EVENT_KEY, None)
            merged.append(base[record_id])
        for instrument in instruments:
            names = (*instrument.fields, f"{instrument.form}_complete")
            data = {name: row[name] for name in names if row.get(name) not in (*_EMPTY, [])}
            if set(data) - {f"{instrument.form}_complete"}:
                entries.setdefault((record_id, instrument.form), []).append(
                    {EVENT_KEY: row.get(EVENT_KEY, ""), **data}
                )
    repeating = {instrument.form: instrument.repeating for instrument in instruments}
    unexpected = set()
    for (record_id, form), found in entries.items():
        if not repeating[form]:
            latest = found.pop()
            base[record_id].update({k: v for k, v in latest.items() if k != EVENT_KEY})
            if found:
                unexpected.add(form)
        merged.extend(
            {
                "record_id": record_id,
                "redcap_repeat_instrument": form,
                "redcap_repeat_instance": number,
                **entry,
            }
            for number, entry in enumerate(found, start=1)
        )
    if unexpected:
        warnings.warn(
            f"filled in several events but not declared repeating: {sorted(unexpected)}. "
            "The latest event fills the record; declare the instrument repeating in the "
            "schema to export every event.",
            stacklevel=3,
        )
    return merged


def event_rows(
    record: Mapping[str, Any],
    instruments: Iterable[Instrument],
    template: Mapping[str, Any],
    schedule: Mapping[str, Mapping[str, bool]],
) -> list[dict[str, Any]]:
    """Return the import rows of one merged longitudinal record, one per event and repeat."""
    rows: dict[tuple, dict[str, Any]] = {}

    def row(event: str, form: str = "", instance: Any = "") -> dict[str, Any]:
        return rows.setdefault(
            (event, form, instance),
            {
                **template,
                "record_id": record["record_id"],
                EVENT_KEY: event,
                "redcap_repeat_instrument": form,
                "redcap_repeat_instance": instance,
            },
        )

    for instrument in instruments:
        block = record.get(instrument.key)
        if not block:
            continue
        events = [event for event, forms in schedule.items() if instrument.form in forms]
        if len(events) != 1:
            raise ValueError(
                f"{instrument.form} is scheduled in {len(events)} events; an instrument of "
                "several events has to be declared repeating in the schema"
            )
        row(events[0]).update(block)
    for element in record.get(REPEATED_KEY, []):
        event, form = element.get(EVENT_KEY), element["redcap_repeat_instrument"]
        if not event:
            raise ValueError(f"a repeated element of {form} does not name its event")
        block = next(v for k, v in element.items() if k not in (*REPEAT_KEYS, EVENT_KEY))
        if schedule.get(event, {}).get(form):
            row(event, form, element["redcap_repeat_instance"]).update(block)
        else:
            row(event).update(block)
    return list(rows.values())
