"""Project schemas and their conversion to and from a data dictionary."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from linkml_runtime.utils.schemaview import SchemaView

from linkml_redcap import importmap
from linkml_redcap.cli import main
from linkml_redcap.data_dictionary import read_data_dictionary, validate_data_dictionary
from linkml_redcap.project import (
    data_dictionary_to_schema,
    instruments,
    load_schema,
    schema_to_data_dictionary,
)

SAMPLE = Path(__file__).parent / "fixtures" / "data_dictionary_sample.csv"

MINIMAL = """
id: https://example.org/tiny
name: tiny
prefixes: {linkml: https://w3id.org/linkml/, tiny: https://example.org/tiny/}
default_prefix: tiny
default_range: string
imports: [linkml:types, https://w3id.org/linkml/redcap-record]
classes:
  Record:
    is_a: StructuredRecord
    tree_root: true
    slots: [baseline]
    slot_usage:
      repeated_elements: {range: TinyRepeatedElement}
  TinyRepeatedElement:
    is_a: RepeatedElement
    slots: [visit]
  Baseline:
    slots: [birth_date, sex, smoker]
  Visit:
    annotations: {redcap_form_name: follow_up}
    slots: [weight, findings]
slots:
  baseline: {range: Baseline, rank: 2}
  visit: {range: Visit, rank: 1}
  birth_date: {title: Date of birth, range: redcap_date, required: true}
  sex: {range: Sex}
  smoker: {range: boolean}
  weight: {title: Weight (kg), range: float, minimum_value: 1, maximum_value: 400}
  findings: {range: Finding, multivalued: true}
enums:
  Sex:
    permissible_values:
      f: {title: Female}
      m: {description: Male}
      "": {description: not recorded}
  Finding:
    permissible_values:
      "1": {title: Fever}
      "2": {title: Cough}
"""


def _view(schema: dict | str) -> SchemaView:
    text = schema if isinstance(schema, str) else yaml.safe_dump(schema, sort_keys=False)
    return SchemaView(text, importmap=importmap())


def test_dictionary_survives_the_trip_through_a_schema():
    fields = read_data_dictionary(SAMPLE)
    schema = data_dictionary_to_schema(fields, name="sample", repeating=["visit"])
    assert schema_to_data_dictionary(_view(schema)) == fields


def test_schema_uses_linkml_where_it_can():
    schema = data_dictionary_to_schema(read_data_dictionary(SAMPLE), name="sample")
    slots = schema["slots"]
    assert slots["date_of_birth"]["range"] == "redcap_date"
    assert slots["height"]["range"] == "integer"
    assert slots["consented"]["range"] == "YesNo"
    assert slots["symptoms"]["multivalued"] is True
    assert slots["qol_selfcare"]["range"] == slots["qol_mobility"]["range"]
    assert schema["enums"][slots["sex"]["range"]]["permissible_values"]["-2"] == {
        "title": "Unknown"
    }
    assert "annotations" not in slots["consented"]
    assert slots["visit_date"]["annotations"] == {
        "redcap_text_validation_type_or_show_slider_number": "date_dmy",
        "redcap_required_field": "y",
    }


def test_instruments_follow_the_schema():
    schema = data_dictionary_to_schema(
        read_data_dictionary(SAMPLE), name="sample", repeating=["visit"]
    )
    demographics, visit = instruments(_view(schema))
    assert (demographics.form, demographics.repeating) == ("demographics", False)
    assert (visit.form, visit.key, visit.repeating) == ("visit", "visit", True)
    assert "intro" in visit.slots and "intro" not in visit.fields
    assert "visit_complete" not in visit.slots


def test_unannotated_schema_yields_a_valid_dictionary():
    fields = schema_to_data_dictionary(_view(MINIMAL))
    assert validate_data_dictionary(fields) == []
    by_name = {field["variable_field_name"]: field for field in fields}
    assert [field["form_name"] for field in fields][:2] == ["follow_up", "follow_up"]
    assert by_name["record_id"]["form_name"] == "follow_up"
    assert by_name["birth_date"] == {
        "variable_field_name": "birth_date",
        "form_name": "baseline",
        "field_type": "text",
        "field_label": "Date of birth",
        "text_validation_type_or_show_slider_number": "date_ymd",
        "required_field": "y",
    }
    assert by_name["sex"]["choices_calculations_slider_labels"] == "f, Female | m, Male"
    assert by_name["smoker"]["field_type"] == "yesno"
    assert by_name["findings"]["field_type"] == "checkbox"
    assert (by_name["weight"]["text_validation_min"], by_name["weight"]["text_validation_max"]) == (
        "1",
        "400",
    )


def test_unknown_repeating_form_is_rejected():
    with pytest.raises(ValueError, match="nope"):
        data_dictionary_to_schema(read_data_dictionary(SAMPLE), name="sample", repeating=["nope"])


def test_cli_round_trip(tmp_path, capsys):
    schema, dictionary = tmp_path / "sample.yaml", tmp_path / "sample.csv"
    assert main(["validate", str(SAMPLE)]) == 0
    assert (
        main(
            [
                "to-schema",
                str(SAMPLE),
                "--name",
                "sample",
                "--repeating",
                "visit",
                "-o",
                str(schema),
            ]
        )
        == 0
    )
    assert main(["to-dictionary", str(schema), "-o", str(dictionary)]) == 0
    assert read_data_dictionary(dictionary) == read_data_dictionary(SAMPLE)
    assert load_schema(schema, merged=True).get_class("Visit") is not None
    capsys.readouterr()


def test_cli_reports_an_invalid_dictionary(tmp_path, capsys):
    broken = tmp_path / "broken.csv"
    broken.write_text(SAMPLE.read_text(encoding="utf-8").replace(",dropdown,", ",picker,"))
    assert main(["validate", str(broken)]) == 1
    assert "is not one of" in capsys.readouterr().err
