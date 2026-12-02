"""Reading, writing and validating data dictionary CSVs."""

from __future__ import annotations

import io
from pathlib import Path

import pytest

from linkml_redcap.data_dictionary import (
    columns,
    format_choices,
    parse_choices,
    read_data_dictionary,
    read_header,
    validate_data_dictionary,
    write_data_dictionary,
)

SAMPLE = Path(__file__).parent / "fixtures" / "data_dictionary_sample.csv"


@pytest.fixture
def fields() -> list[dict[str, str]]:
    return read_data_dictionary(SAMPLE)


def test_columns_are_the_redcap_headers():
    header = list(columns().values())
    assert len(header) == 18
    assert header == read_header(SAMPLE)


def test_empty_cells_are_left_out(fields):
    assert fields[0] == {
        "variable_field_name": "record_id",
        "form_name": "demographics",
        "field_type": "text",
        "field_label": "Record ID",
    }


def test_write_then_read_returns_the_same_fields(fields, tmp_path):
    target = tmp_path / "dictionary.csv"
    write_data_dictionary(fields, target)
    assert read_data_dictionary(target) == fields
    assert read_header(target) == list(columns().values())


def test_slider_and_calc_cells_survive(fields):
    by_name = {field["variable_field_name"]: field for field in fields}
    buffer = io.StringIO()
    write_data_dictionary([by_name["pain"], by_name["bmi"]], buffer)
    assert "none | moderate | worst" in buffer.getvalue()
    assert '"round([weight]/(([height]/100)^2),1)"' in buffer.getvalue()


def test_unknown_attribute_is_rejected(fields):
    with pytest.raises(ValueError, match="labl"):
        write_data_dictionary([{**fields[0], "labl": "x"}], io.StringIO())


def test_wrong_column_count_is_rejected():
    with pytest.raises(ValueError, match="18 columns"):
        read_data_dictionary(io.StringIO("a,b\n1,2\n"))


def test_choices_round_trip():
    text = "1, Female | 2, Male | -2, Unknown, not asked"
    pairs = parse_choices(text)
    assert pairs == [("1", "Female"), ("2", "Male"), ("-2", "Unknown, not asked")]
    assert format_choices(pairs) == text


def test_sample_is_valid(fields):
    assert validate_data_dictionary(SAMPLE) == []
    assert validate_data_dictionary(fields) == []


def test_relabelled_header_is_reported():
    text = SAMPLE.read_text(encoding="utf-8").replace('"Variable / Field Name"', "1", 1)
    errors = validate_data_dictionary(io.StringIO(text))
    assert errors == ["header: column 1 is '1', REDCap exports 'Variable / Field Name'"]


def _broken(fields, name, **changes):
    return [
        {k: v for k, v in {**field, **changes}.items() if v != ""}
        if field["variable_field_name"] == name
        else field
        for field in fields
    ]


@pytest.mark.parametrize(
    ("name", "changes", "message"),
    [
        ("record_id", {"field_type": "dropdown"}, "record identifier"),
        ("sex", {"field_type": "picker"}, "is not one of"),
        ("sex", {"variable_field_name": "Sex"}, "not a valid REDCap name"),
        ("sex", {"variable_field_name": "date_of_birth"}, "used more than once"),
        ("sex", {"variable_field_name": "a___b"}, "reserved for checkboxes"),
        ("sex", {"choices_calculations_slider_labels": ""}, "needs choices"),
        ("sex", {"choices_calculations_slider_labels": "1, A | 1, B"}, "not unique"),
        ("sex", {"choices_calculations_slider_labels": "Female | Male"}, "'code, label'"),
        ("sex", {"field_label": ""}, "'field_label' is required"),
        ("sex", {"custom_alignment": "XX"}, "is not one of"),
        ("bmi", {"choices_calculations_slider_labels": ""}, "needs a calculation"),
        ("pain", {"choices_calculations_slider_labels": "a | b | c | d"}, "three labels"),
        ("weight", {"text_validation_type_or_show_slider_number": ""}, "needs a validation type"),
        ("symptoms", {"text_validation_type_or_show_slider_number": "integer"}, "cannot have"),
        ("visit_date", {"form_name": "demographics"}, "not contiguous"),
        ("email", {"variable_field_name": "demographics_complete"}, "reserved by REDCap"),
        ("qol_selfcare", {"field_type": "checkbox"}, "differs in type or choices"),
    ],
)
def test_each_rule_reports_its_problem(fields, name, changes, message):
    errors = validate_data_dictionary(_broken(fields, name, **changes))
    assert any(message in error for error in errors), errors


def test_split_matrix_group_is_reported(fields):
    reordered = [f for f in fields if f["variable_field_name"] != "qol_selfcare"]
    reordered.append(next(f for f in fields if f["variable_field_name"] == "qol_selfcare"))
    assert any("not contiguous" in error for error in validate_data_dictionary(reordered))


def test_an_autocomplete_dropdown_is_valid(tmp_path):
    fields = read_data_dictionary(SAMPLE)
    dropdown = next(f for f in fields if f["field_type"] == "dropdown")
    dropdown["text_validation_type_or_show_slider_number"] = "autocomplete"
    target = tmp_path / "dd.csv"
    write_data_dictionary(fields, target)
    assert validate_data_dictionary(target) == []

    text = next(f for f in fields if f["field_type"] == "text" and f is not fields[0])
    text["text_validation_type_or_show_slider_number"] = "autocomplete"
    write_data_dictionary(fields, target)
    assert any("only a dropdown" in problem for problem in validate_data_dictionary(target))
