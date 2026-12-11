"""Command-line entry point for Open Dev Toolkit."""

import argparse
import csv
import hashlib
import json
import sys
import re
from contextlib import nullcontext
from pathlib import Path


def text_input(filename, *, newline=None, encoding="utf-8"):
    """Open a UTF-8 file or borrow standard input for the duration of a command."""
    if filename == "-":
        return nullcontext(sys.stdin)
    return Path(filename).open(encoding=encoding, newline=newline)

    
def add_json_command(commands):
    def format_json(args):
        with text_input(args.file) as stream:
            document = json.load(stream)
        if args.compact:
            print(json.dumps(document, separators=(",", ":"), allow_nan=False, sort_keys=args.sort_keys))
        else:
            indent = 2 if args.indent is None else args.indent
            print(json.dumps(document, indent=indent, allow_nan=False, sort_keys=args.sort_keys))
            
    def indentation(value):
        try:
            width = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError("indent must be an integer from 0 to 8") from None
        if not 0 <= width <= 8:
            raise argparse.ArgumentTypeError("indent must be an integer from 0 to 8")
        return width
    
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

    
def add_csv_command(commands):
    def csv_delimiter(value):
        if len(value) != 1 or value in '\r\n"':
            raise argparse.ArgumentTypeError("delimiter must be one character other than a newline or quote")
        return value
    
    def convert_csv(args):
        with text_input(args.file, newline="", encoding="utf-8-sig") as stream:
            reader = csv.reader(stream, delimiter=args.delimiter, strict=True)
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


def add_hash_command(commands):
    def hash_file(args):
        with Path(args.file).open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256")
        print(digest.hexdigest())
        
    hash_command = commands.add_parser(
        "sha256",
        help="print the SHA-256 digest of a file",
        description="Print the hexadecimal SHA-256 digest of a file.",
    )
    hash_command.add_argument("file", metavar="FILE", help="path to the file to read as bytes")
    hash_command.set_defaults(run=hash_file)

    
def add_stats_command(commands):
    def count_text(args):
        with text_input(args.file) as stream:
            content = stream.read()
        print(f"Lines: {len(content.splitlines())}")
        print(f"Words: {len(content.split())}")
        print(f"Characters: {len(content)}")
    
    stats_command = commands.add_parser(
        "text-stats",
        help="count lines, words, and characters in a text file",
        description="Count lines, whitespace-separated words, and Unicode characters.",
    )
    stats_command.add_argument(
        "file",
        metavar="FILE",
        help="UTF-8 text file or - to read from standard input",
    )
    stats_command.set_defaults(run=count_text)

    
def add_line_endings_command(commands):
    def count_line_endings(args):
        content = Path(args.file).read_bytes()
        crlf_count = content.count(b"\r\n")
        lf_count = content.count(b"\n") - crlf_count
        cr_count = content.count(b"\r") - crlf_count
        print(f"LF: {lf_count}")
        print(f"CRLF: {crlf_count}")
        print(f"CR: {cr_count}")
    
    endings_command = commands.add_parser(
        "line-endings",
        help="count LF, CRLF, and CR line endings",
        description="Count LF, CRLF, and CR line endings in a file.",
    )
    endings_command.add_argument("file", metavar="FILE", help="path to the file to read as bytes")
    endings_command.set_defaults(run=count_line_endings)    

    
def add_json_pointer_command(commands):
    def extract_json_pointer(args):
        with text_input(args.file) as stream:
            document = json.load(stream)
        pointer = args.pointer
        if pointer == "":
            print(json.dumps(document, indent=2))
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
        print(json.dumps(document, indent=2))
    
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

    
def add_jsonl_to_json_command(commands):
    def convert_jsonl_to_json(args):
        records = []
        with text_input(args.file) as stream:
            for line_number, line in enumerate(stream, start=1):
                line = line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                    records.append(record)
                except json.JSONDecodeError as error:
                    print(f"JSON parse error on line {line_number}: {error}", file=sys.stderr)
                    sys.exit(1)
        print(json.dumps(records, indent=2, ensure_ascii=False))
    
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

    
def build_parser():
    parser = argparse.ArgumentParser(
        prog="python -m open_dev_toolkit",
        description="Format JSON, convert CSV, hash files, and count text and line endings.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    
    commands_to_add = [add_json_command, 
                       add_csv_command, 
                       add_hash_command, 
                       add_stats_command, 
                       add_line_endings_command,
                       add_json_pointer_command,
                       add_jsonl_to_json_command]

    for add_command in commands_to_add:
        add_command(commands)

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
