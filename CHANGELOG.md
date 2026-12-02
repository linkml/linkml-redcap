# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).
Because downstream schemas import this package, see
[`instructions/COMPATIBILITY.md`](instructions/COMPATIBILITY.md) for what counts
as a breaking change.

## [Unreleased]

## [0.1.3] - 2026-12-02

### Added

- **`data_dictionary` reader, writer and validator** (#22, #6). The schema now
  has a consumer:
  - `read_data_dictionary(source)` and `write_data_dictionary(fields, target)`
    handle the 18-column CSV. Column names and order come from the schema:
    every `Field` attribute carries the REDCap header as its `title`.
  - `validate_data_dictionary(source)` reports what REDCap rejects or silently
    miss imports: a non-text record identifier, split forms, invalid or repeated
    variable names, unknown field or validation types, choice fields without
    well-formed choices, split or mixed matrix groups, reserved names.
  - `parse_choices` / `format_choices` are the one place the choices cell is
    read and written.
- **`project`**: the LinkML schema of one REDCap project (#24).
  - `data_dictionary_to_schema(fields, name=...)` turns a downloaded data
    dictionary into a project schema that specialises `StructuredRecord`.
  - `schema_to_data_dictionary(view)` is the inverse. A column comes from the
    slot annotation `redcap_<column>` when set and is otherwise derived from
    the LinkML definition, so a schema annotates only what LinkML cannot say.
  - `instruments(view)` lists the instruments a project schema declares.
  - `load_schema(path, merged=False)` loads a schema that imports this package
    without the network.
- **`linkml-redcap` command** with `validate`, `to-schema`, `to-dictionary` and
  `importmap`.
- Round-trip fidelity tests (#9): CSV to fields to CSV, and data dictionary to
  schema to data dictionary, over a fixture with every field type.
- Python 3.13.
- Dropdowns with autocomplete (`autocomplete` in the validation column) are
  accepted by the schema and the validator.
- **Merged longitudinal records.** `group_flat_records()` without `event_aware`
  now keeps `redcap_event_name` on each repeated element, `ungroup_records()`
  writes each element back to its event, and `RepeatedElement` declares the
  slot. One record per individual can thus hold all events of a longitudinal
  project.
  `linkml_redcap.project.merge_events()` prepares such an export from the
  instruments of a project schema, and `event_rows()` returns a merged record
  to the rows of its events, given the project's schedule.

### Changed

- README and docs landing page now lead with the `imports:` usage — the
  canonical-URI import line and both importmap resolution paths
  (`SchemaView(..., importmap=importmap())` and the
  `linkml-redcap-importmap` → `--importmap` CLI route). Previously this was
  documented only in the mapping-workflow page and the `_importmap` module
  docstring, so the package's primary usage pattern was not discoverable from
  GitHub/PyPI.

### Notes

- Additive. No schema element was renamed or removed; the 18 `title` values are
  new metadata on existing attributes.

## [0.1.2] - 2026-08-08

### Added

- **`record.checkbox`** — lossless, vendor-neutral bridge between REDCap's flat
  checkbox export columns (`<field>___<code>` holding `"1"`/`"0"`) and the
  semantic multivalued-slot shape (`field: ["1", "2"]`) a LinkML project schema
  declares:
  - `collapse_checkboxes(record, checkbox_map)` — flat columns → list of
    checked option codes; descends into `repeated_elements` and arbitrary
    nesting, so it composes directly with `group_flat_records`;
  - `expand_checkboxes(record, checkbox_map)` — the full-width inverse (every
    option column emitted), producing exactly the shape `ungroup_records`
    accepts for a REDCap import file; raises on undeclared codes instead of
    dropping them;
  - `infer_checkbox_map(columns)` — recover `{field: [codes]}` from the export
    columns themselves;
  - `checkbox_map_from_data_dictionary(rows)` — build the authoritative map
    from data dictionary rows (both the 18 CSV headers and the snake_case
    schema aliases are accepted);
  - `checkbox_column(field, code)` — reproduces REDCap's column-name
    sanitisation (lower-case; non-`[a-z0-9_]` → `_`, so option code `-2`
    becomes `field____2`), keeping signed/alphanumeric codes round-trippable.
  All exported from `linkml_redcap.record`.

### Notes

- Purely additive; no schema element changed. The `CheckboxState` enum already
  documented the per-column value space — this release adds the structural
  conversion that was previously left to each consuming project (e.g., rarelink)

## [0.1.1] - 2026-08-01

### Added

- `importmap()` / `write_importmap()` and the `linkml-redcap-importmap` console
  script, so a downstream schema can resolve its `imports:` from the installed
  package instead of copying the schema YAML into its own tree. Use
  `SchemaView(path, importmap=importmap())` in Python, or
  `linkml-redcap-importmap importmap.json` followed by
  `gen-project --importmap importmap.json ...` for the LinkML CLI generators.

### Changed

- Documentation now shows the **canonical URI** import form
  (`https://w3id.org/linkml/redcap-record`) rather than the bare name
  `redcap_record`. A bare import cannot resolve from a schema in a subdirectory:
  linkml-runtime's `imports_closure()` rewrites it relative to the importing file
  (`if "/" in sn and ":" not in i`), so it never reaches the importmap. Imports
  containing `:` are exempt. Bare names remain mapped for schemas that sit next to
  the import root.

### Notes

- No schema element changed, so the compatibility surface in
  `instructions/COMPATIBILITY.md` is untouched.

## [0.1.0] - 2026-06-24

Initial release.

### Added

- **`data_dictionary` submodule** — a LinkML meta-schema for the REDCap data
  dictionary (18-column CSV): classes `DataDictionary`, `Field`, `Choice`,
  `Instrument`; enums `FieldType`, `TextValidationType` (incl. the comma-decimal
  and seconds variants), `CustomAlignment`, `IdentifierStatus`, `MatrixRanking`.
- **`record` submodule** — a LinkML schema for REDCap record data in both
  serializations:
  - `FlatRecord` (abstract) — the flat export row;
  - `StructuredRecord` / `RepeatedElement` (abstract, generic, lossless) — the
    record-grouped form of REDCap's own record-and-repeats model;
  - structural slots (`record_id`, `redcap_event_name`,
    `redcap_repeat_instrument`, `redcap_repeat_instance`,
    `redcap_data_access_group`, `redcap_survey_identifier`, `repeated_elements`);
  - universal value-space enums (`FormCompleteStatus`, `YesNo`, `TrueFalse`,
    `CheckboxState`);
  - typed REDCap primitives (`redcap_date`, `redcap_datetime`, `redcap_time`,
    `redcap_integer`, `redcap_number`, `redcap_email`).
- **`record.grouping`** — generic, dependency-free flat ⇄ structured grouping
  helper (`group_flat_records` / `ungroup_records`).
- Loader API (`schema_path`, `schema_view`) for both submodules, resolving
  schemas via `importlib.resources`.
- Backwards-compatibility guard (`tests/test_public_surface.py`) that fails CI if
  a frozen public schema name disappears.
- Project hygiene: pre-commit (ruff, yamllint, codespell, typos), Dependabot
  (GitHub Actions + Python), `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, and the
  design/compatibility/mapping docs under `instructions/`.

[Unreleased]: https://github.com/linkml/linkml-redcap/compare/v0.1.3...HEAD
[0.1.3]: https://github.com/linkml/linkml-redcap/compare/v0.1.2...v0.1.3
[0.1.0]: https://github.com/linkml/linkml-redcap/releases/tag/v0.1.0
