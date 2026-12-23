"""Command-line entry point for Open Dev Toolkit."""

import argparse
import csv
import hashlib
import json
import sys
import re
from contextlib import nullcontext
from itertools import chain
from pathlib import Path


def text_input(filename, *, newline=None, encoding="utf-8"):
    """Open a UTF-8 file or borrow standard input for the duration of a command."""
    if filename == "-":
        return nullcontext(sys.stdin)
    return Path(filename).open(encoding=encoding, newline=newline)


def binary_input(filename):
    """Open a file as bytes or borrow binary standard input."""
    if filename == "-":
        return nullcontext(sys.stdin.buffer)
    return Path(filename).open("rb")


def format_json(args):
    with text_input(args.file) as stream:
        document = json.load(stream)
    if args.compact:
        print(json.dumps(document, separators=(",", ":"), allow_nan=False, sort_keys=args.sort_keys))
    else:
        indent = 2 if args.indent is None else args.indent
        print(json.dumps(document, indent=indent, allow_nan=False, sort_keys=args.sort_keys))


def convert_csv(args):
    with text_input(args.file, newline="", encoding="utf-8-sig") as stream:
        lines = stream
        if args.file == "-":
            # Remove the BOM before the CSV reader interprets header quotes.
            first_line = next(stream, "").removeprefix("\ufeff")
            lines = chain((first_line,), stream) if first_line else stream
        reader = csv.reader(lines, delimiter=args.delimiter, strict=True)
        try:
            headers = next(reader, [])
            if not headers or any(not header.strip() for header in headers):
                raise ValueError("CSV requires a header row with nonblank names")
            if len(headers) != len(set(headers)):
                raise ValueError("CSV column names must be unique")

            selected_columns = args.column

            if selected_columns:
                if len(selected_columns) != len(set(selected_columns)):
                    raise ValueError("Selected CSV columns must be unique")

                unknown_columns = [
                    column for column in selected_columns if column not in headers
                ]

                if unknown_columns:
                    raise ValueError(
                        f"Unknown CSV column(s): {', '.join(unknown_columns)}"
                    )

                column_indices = [headers.index(column) for column in selected_columns]
                output_headers = selected_columns
            else:
                column_indices = list(range(len(headers)))
                output_headers = headers

            records = []

            for row in reader:
                if not row:
                    continue
                if len(row) != len(headers):
                    raise ValueError(
                        f"CSV row ending on line {reader.line_num} has {len(row)} fields"
                        f" (expected {len(headers)})"
                    )
                records.append(
                    dict(zip(output_headers, (row[index] for index in column_indices)))
                )
        except csv.Error as error:
            raise ValueError(f"CSV parse error on line {reader.line_num}: {error}") from error

    print(json.dumps(records, indent=2))


def _binary_input(filename):
    """Binary stream for a file path, or stdin for `-` (never closed)."""
    if filename == "-":
        return nullcontext(sys.stdin.buffer)
    return Path(filename).open("rb")


def expected_digest(value):
    if len(value) != 64 or any(c not in "0123456789abcdefABCDEF" for c in value):
        raise argparse.ArgumentTypeError(
            "--expect must be exactly 64 hexadecimal characters")
    return value.lower()


def hash_file(args):
    with _binary_input(args.file) as stream:
        digest = hashlib.file_digest(stream, "sha256")
    actual = digest.hexdigest()
    print(actual)
    if args.expect is not None and actual != args.expect:
        print(f"sha256 mismatch: expected {args.expect}, got {actual}", file=sys.stderr)
        sys.exit(1)


def count_text(args):
    with text_input(args.file) as stream:
        content = stream.read()
    counts = {
        "lines": len(content.splitlines()),
        "words": len(content.split()),
        "characters": len(content),
    }
    if args.json:
        print(json.dumps(counts))
    else:
        print(f"Lines: {counts['lines']}")
        print(f"Words: {counts['words']}")
        print(f"Characters: {counts['characters']}")


def count_line_endings(args):
    with binary_input(args.file) as stream:
        content = stream.read()
    crlf_count = content.count(b"\r\n")
    lf_count = content.count(b"\n") - crlf_count
    cr_count = content.count(b"\r") - crlf_count
    print(f"LF: {lf_count}")
    print(f"CRLF: {crlf_count}")
    print(f"CR: {cr_count}")


def indentation(value):
    try:
        width = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("indent must be an integer from 0 to 8") from None
    if not 0 <= width <= 8:
        raise argparse.ArgumentTypeError("indent must be an integer from 0 to 8")
    return width


def csv_delimiter(value):
    if len(value) != 1 or value in '\r\n"':
        raise argparse.ArgumentTypeError("delimiter must be one character other than a newline or quote")
    return value

def extract_json_pointer(args):
    with text_input(args.file) as stream:
        document = json.load(stream)
    pointer = args.pointer
    if pointer == "":
        print(json.dumps(document, indent=2, allow_nan=False))
        return
    if not pointer.startswith("/"):
        raise ValueError("JSON Pointer must start with '/'")
    parts = pointer[1:].split("/")
    for part in parts:
        if re.search(r"~(?![01])", part):
            raise ValueError(f"Invalid escape sequence in '{part}'")
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(document, list):
            if not re.fullmatch(r"0|[1-9][0-9]*", part):
                raise ValueError(f"Invalid array index '{part}' in JSON Pointer")
            try:
                document = document[int(part)]
            except (ValueError, IndexError):
                raise ValueError(f"Invalid array index '{part}' in JSON Pointer") from None
        elif isinstance(document, dict):
            if part not in document:
                raise ValueError(f"Key '{part}' not found in JSON document")
            document = document[part]
        else:
            raise ValueError(f"Cannot traverse into non-container type at '{part}'")
    print(json.dumps(document, indent=2, allow_nan=False))
def _reject_nonfinite(value):
    raise ValueError(f"non-finite number {value!r} is not valid JSON")


def convert_jsonl_to_json(args):
    records = []
    with text_input(args.file) as stream:
        for line_number, line in enumerate(stream, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line, parse_constant=_reject_nonfinite)
                records.append(record)
            except ValueError as error:
                print(f"JSON parse error on line {line_number}: {error}", file=sys.stderr)
                sys.exit(1)
    print(json.dumps(records, indent=2, ensure_ascii=False))

def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m open_dev_toolkit",
        description="Format JSON, convert CSV, hash files, and count text and line endings.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    json_command = commands.add_parser(
        "json-format",
        help="format a JSON document",
        description="Pretty-print a JSON document to standard output.",
    )
    json_command.add_argument(
        "file",
        metavar="FILE",
        help="UTF-8 JSON file or - to read from standard input",
    )
    json_style = json_command.add_mutually_exclusive_group()
    json_style.add_argument("--indent", type=indentation, default=None, help="indent width (default: 2)")
    json_style.add_argument("--compact", action="store_true", help="emit one compact line with no extra spaces")
    json_command.add_argument("--sort-keys", action="store_true", help="sort keys in JSON objects")
    json_command.set_defaults(run=format_json)

    csv_command = commands.add_parser(
        "csv-to-json",
        help="convert CSV rows to JSON objects",
        description="Convert CSV rows to a JSON array of objects using column names as keys.",
    )
    csv_command.add_argument(
        "file",
        metavar="FILE",
        help="UTF-8 CSV file with a header row or - to read from standard input",
    )
    csv_command.add_argument("--delimiter", type=csv_delimiter, default=",", help="field separator (default: comma)")

    csv_command.add_argument(
        "--column",
        action="append",
        default=None,
        metavar="NAME",
        help="select a CSV column (can be specified multiple times)",
    )

    csv_command.set_defaults(run=convert_csv)

    hash_command = commands.add_parser(
        "sha256",
        help="print the SHA-256 digest of a file",
        description="Print the hexadecimal SHA-256 digest of a file.",
    )
    hash_command.add_argument("file", metavar="FILE", help="path to the file to read as bytes, or - to read stdin as bytes")
    hash_command.add_argument(
        "--expect", metavar="HEX", type=expected_digest,
        help="expected SHA-256 digest (64 hexadecimal characters); "
             "exit 1 with a message on stderr if the file digest differs",
    )
    hash_command.set_defaults(run=hash_file)

    stats_command = commands.add_parser(
        "text-stats",
        help="count lines, words, and characters",
        description="Count lines, whitespace-separated words, and Unicode characters.",
    )
    stats_command.add_argument(
        "file",
        metavar="FILE",
        help="UTF-8 text file or - to read from standard input",
    )
    stats_command.add_argument(
        "--json", action="store_true",
        help="print lines, words, and characters as a JSON object",
    )
    stats_command.set_defaults(run=count_text)

    endings_command = commands.add_parser(
        "line-endings",
        help="count LF, CRLF, and CR line endings",
        description="Count LF, CRLF, and CR line endings in a file or standard input.",
    )
    endings_command.add_argument(
        "file",
        metavar="FILE",
        help="path to the file to read as bytes or - to read from standard input",
    )
    endings_command.set_defaults(run=count_line_endings)
    
    json_pointer_command = commands.add_parser(
        "json-get",
        help="extract a nested value from a configuration file",
        description="Extract a nested value from a JSON document using a JSON Pointer.",
    )
    json_pointer_command.add_argument(
        "file",
        metavar="FILE",
        help="UTF-8 JSON file or - to read from standard input",
    )
    json_pointer_command.add_argument(
        "pointer",
        metavar="POINTER",
        nargs="?",
        default="",
        help="JSON Pointer string (e.g., /users/user1/name). Defaults to the root of the document.",
    )
    json_pointer_command.set_defaults(run=extract_json_pointer)
    
    jsonl_to_json_command = commands.add_parser(
        "jsonl-to-json",
        help="convert JSON Lines to a JSON array",
        description="Convert a file in JSON Lines format to a JSON array.",
    )
    jsonl_to_json_command.add_argument(
        "file",
        metavar="FILE",
        help="UTF-8 JSON Lines file or - to read from standard input",
    )
    jsonl_to_json_command.set_defaults(run=convert_jsonl_to_json)

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        args.run(args)
    except (OSError, ValueError, csv.Error, RecursionError) as error:
        print(f"{args.command}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
