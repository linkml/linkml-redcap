"""Command line interface: ``linkml-redcap``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from linkml_redcap._importmap import write_importmap
from linkml_redcap.data_dictionary import (
    read_data_dictionary,
    validate_data_dictionary,
    write_data_dictionary,
)
from linkml_redcap.project import data_dictionary_to_schema, load_schema, schema_to_data_dictionary


def _validate(args: argparse.Namespace) -> int:
    errors = validate_data_dictionary(args.dictionary)
    for error in errors:
        print(error, file=sys.stderr)
    if not errors:
        print(f"{args.dictionary}: valid")
    return 1 if errors else 0


def _to_schema(args: argparse.Namespace) -> int:
    import yaml

    schema = data_dictionary_to_schema(
        read_data_dictionary(args.dictionary),
        name=args.name,
        schema_id=args.id,
        repeating=args.repeating,
    )
    text = yaml.safe_dump(schema, sort_keys=False, allow_unicode=True, width=100)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return 0


def _to_dictionary(args: argparse.Namespace) -> int:
    fields = schema_to_data_dictionary(load_schema(args.schema))
    errors = validate_data_dictionary(fields)
    for error in errors:
        print(error, file=sys.stderr)
    write_data_dictionary(fields, args.output or sys.stdout)
    return 1 if errors else 0


def _importmap(args: argparse.Namespace) -> int:
    print(write_importmap(args.path))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="linkml-redcap", description="LinkML tooling for REDCap projects."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="check a data dictionary CSV")
    validate.add_argument("dictionary", type=Path)
    validate.set_defaults(run=_validate)

    to_schema = commands.add_parser(
        "to-schema", help="build a LinkML project schema from a data dictionary CSV"
    )
    to_schema.add_argument("dictionary", type=Path)
    to_schema.add_argument("--name", required=True, help="schema name, e.g. my_registry")
    to_schema.add_argument("--id", help="schema URI")
    to_schema.add_argument(
        "--repeating", nargs="*", default=[], metavar="FORM", help="repeating instruments"
    )
    to_schema.add_argument("-o", "--output", type=Path)
    to_schema.set_defaults(run=_to_schema)

    to_dictionary = commands.add_parser(
        "to-dictionary", help="write the data dictionary CSV of a LinkML project schema"
    )
    to_dictionary.add_argument("schema", type=Path)
    to_dictionary.add_argument("-o", "--output", type=Path)
    to_dictionary.set_defaults(run=_to_dictionary)

    import_map = commands.add_parser(
        "importmap", help="write an importmap for the stock LinkML generators"
    )
    import_map.add_argument("path", nargs="?", default="importmap.json")
    import_map.set_defaults(run=_importmap)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
