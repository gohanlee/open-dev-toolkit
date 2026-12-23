"""Exercise the CLI as a caller would."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent


def cli(*args, input_text=None, input_bytes=None):
    if input_text is not None and input_bytes is not None:
        raise ValueError("pass either input_text or input_bytes, not both")
    options = {
        "input": input_text if input_bytes is None else input_bytes,
        "capture_output": True,
        "env": {**os.environ, "PYTHONIOENCODING": "utf-8"},
        "check": False,
    }
    if input_bytes is None:
        options["encoding"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-m", "open_dev_toolkit", *map(str, args)],
        cwd=ROOT,
        **options,
    )


class CliTests(unittest.TestCase):
    def test_help_lists_commands(self):
        result = cli("--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        for command in ("json-format", "csv-to-json", "sha256", "text-stats", "line-endings"):
            with self.subTest(command=command):
                self.assertIn(command, result.stdout)

    def test_subcommand_help_describes_command_and_file(self):
        cases = (
            (
                "json-format",
                "Pretty-print a JSON document to standard output.",
                "UTF-8 JSON file or - to read from standard input",
            ),
            (
                "csv-to-json",
                "Convert CSV rows to a JSON array of objects using column names as keys.",
                "UTF-8 CSV file with a header row or - to read from standard input",
            ),
            (
                "sha256",
                "Print the hexadecimal SHA-256 digest of a file.",
                "path to the file to read as bytes",
            ),
            (
                "text-stats",
                "Count lines, whitespace-separated words, and Unicode characters.",
                "UTF-8 text file or - to read from standard input",
            ),
            (
                "line-endings",
                "Count LF, CRLF, and CR line endings in a file or standard input.",
                "path to the file to read as bytes or - to read from standard input",
            ),
        )
        for command, description, file_help in cases:
            with self.subTest(command=command):
                result = cli(command, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stderr, "")
                output = " ".join(result.stdout.split())
                self.assertIn(description, output)
                self.assertIn(f"FILE {file_help}", output)

    def test_json_format_round_trips_nested_unicode_file(self):
        data = {"items": [{"name": "caf\u00e9 \u6771\u4eac", "flags": [True, False, None]}]}
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "input.json"
            source.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            result = cli("json-format", source)

        self.assertEqual(result.returncode, 0, result.stderr)
        formatted = json.loads(result.stdout)
        self.assertEqual(formatted, data)
        flags = formatted["items"][0]["flags"]
        self.assertIs(flags[0], True)
        self.assertIs(flags[1], False)

    def test_json_format_respects_indent(self):
        result = cli("json-format", "-", "--indent", "4", input_text='{"ok":true}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '{\n    "ok": true\n}\n')

    def test_json_format_compact_outputs_single_line(self):
        result = cli("json-format", "-", "--compact", input_text='{\n  "ok": true,\n  "items": [1, 2]\n}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '{"ok":true,"items":[1,2]}\n')

    def test_json_format_sorts_keys_only_with_flag(self):
        source = '{"z":[{"d":2,"c":1},3,1],"a":0}'
        sorted_source = '{"a":0,"z":[{"c":1,"d":2},3,1]}'
        directory = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(directory) / "config.json"
        path.write_text(source, encoding="utf-8")

        for style in ((), ("--compact",)):
            for options, expected in (((), source), (("--sort-keys",), sorted_source)):
                with self.subTest(style=style, options=options):
                    result = cli("json-format", path, *style, *options)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    actual = json.dumps(json.loads(result.stdout), separators=(",", ":"))
                    self.assertEqual(actual, expected)

    def test_json_format_rejects_compact_with_indent(self):
        result = cli("json-format", "-", "--compact", "--indent", "2", input_text='{"ok":true}')
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("not allowed with argument", result.stderr)

    def test_json_format_rejects_malformed_json(self):
        result = cli("json-format", "-", input_text='{"ok":')
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("json-format", result.stderr)

    def test_json_format_rejects_nonfinite_numbers(self):
        result = cli("json-format", "-", input_text="[NaN]")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")

    def test_json_format_rejects_invalid_indent(self):
        result = cli("json-format", "-", "--indent", "-1", input_text="{}")
        self.assertEqual(result.returncode, 2)
        self.assertIn("indent must be", result.stderr)

    def test_csv_conversion_preserves_strings_and_quoted_fields(self):
        source = 'name;code;note\nAva;007;"hello; world"\n'
        result = cli("csv-to-json", "-", "--delimiter", ";", input_text=source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [{"name": "Ava", "code": "007", "note": "hello; world"}],
        )

    def test_csv_rejects_invalid_delimiters(self):
        for delimiter in ("", "::", '"', "\n", "\r"):
            with self.subTest(delimiter=repr(delimiter)):
                result = cli(
                    "csv-to-json",
                    "-",
                    "--delimiter",
                    delimiter,
                    input_text="name\nAva\n",
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertEqual(result.stdout, "")
                self.assertIn("delimiter must be one character", result.stderr)
                self.assertIn("other than a newline or quote", result.stderr)

    def test_csv_stdin_strips_a_single_leading_bom(self):
        source = "\ufeffname;code\nAva;007\n"
        result = cli("csv-to-json", "-", "--delimiter", ";", input_text=source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [{"name": "Ava", "code": "007"}],
        )

    def test_csv_stdin_bom_keeps_quoted_multiline_fields(self):
        source = '\ufeffname;note\nAva;"hello;\nworld"\n'
        result = cli("csv-to-json", "-", "--delimiter", ";", input_text=source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [{"name": "Ava", "note": "hello;\nworld"}],
        )

    def test_csv_stdin_bom_before_quoted_header(self):
        source = '\ufeff"full;name";code\nAva;007\n'
        result = cli("csv-to-json", "-", "--delimiter", ";", input_text=source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [{"full;name": "Ava", "code": "007"}])

    def test_csv_selects_columns_in_requested_order(self):
        source = "id,name,city\n1,Sam,Pune\n2,Riya,Mumbai\n"
        result = cli(
            "csv-to-json",
            "-",
            "--column", "city",
            "--column", "name",
            input_text=source,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            [
                {"city": "Pune", "name": "Sam"},
                {"city": "Mumbai", "name": "Riya"},
            ],
        )

    def test_csv_rejects_repeated_selected_columns(self):
        source = "id,name\n1,Sam\n"
        result = cli(
            "csv-to-json",
            "-",
            "--column", "name",
            "--column", "name",
            input_text=source,
        )

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("unique", result.stderr)

    def test_csv_rejects_unknown_selected_columns(self):
        source = "id,name\n1,Sam\n"
        result = cli(
            "csv-to-json",
            "-",
            "--column", "age",
            input_text=source,
        )

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("Unknown CSV column", result.stderr)


    def test_csv_file_preserves_newlines_in_quoted_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "table.csv"
            path.write_bytes(b'id,note\r\n1,"one\r\ntwo"\r\n')
            result = cli("csv-to-json", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [{"id": "1", "note": "one\r\ntwo"}])

    def test_csv_file_accepts_utf8_bom(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "table.csv"
            path.write_bytes(b"\xef\xbb\xbfname,code\nAva,007\n")
            result = cli("csv-to-json", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [{"name": "Ava", "code": "007"}])

    def test_csv_rejects_rows_with_wrong_number_of_fields(self):
        for row in ("a", "a,b,c"):
            with self.subTest(row=row):
                result = cli("csv-to-json", "-", input_text=f"first,second\n{row}\n")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn("line 2", result.stderr)

    def test_csv_wrong_field_count_after_multiline_record_reports_physical_line(self):
        for row in ("3", "3,x,y"):
            with self.subTest(row=row):
                source = f'id,note\n1,"first\nsecond"\n{row}\n'
                result = cli("csv-to-json", "-", input_text=source)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn("line 4", result.stderr)
                self.assertIn("expected 2", result.stderr)

    def test_csv_reports_physical_line_for_unterminated_quotes(self):
        cases = (
            (b'id,"note\r\ncontinued', 2),
            (b'id,note\r\n1,ok\r\n2,"unfinished\r\ncontinued', 4),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "malformed.csv"
            for source, line in cases:
                with self.subTest(line=line):
                    path.write_bytes(source)
                    result = cli("csv-to-json", path)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"line {line}", result.stderr)

    def test_csv_rejects_duplicate_column_names(self):
        result = cli("csv-to-json", "-", input_text="name,name\nAva,Bo\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("unique", result.stderr)
    
    def test_csv_rejects_blank_column_names(self):
        cases = (
            ("empty header", "name,,age\nAva,,20\n"),
            ("whitespace-only header", "name,   ,age\nAva,   ,20\n"),
        )

        for description, source in cases:
            with self.subTest(header=description):
                result = cli("csv-to-json", "-", input_text=source)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, "")
                self.assertIn("nonblank names", result.stderr)


    def test_csv_header_only_outputs_empty_array(self):
        result = cli("csv-to-json", "-", input_text="id,name\n")

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout), [])

    def test_csv_blank_separator_line_is_not_a_record(self):
        source = "id,name\n1,Ava\n\n2,Bo\n"
        result = cli("csv-to-json", "-", input_text=source)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            json.loads(result.stdout),
            [{"id": "1", "name": "Ava"}, {"id": "2", "name": "Bo"}],
        )

    def test_sha256_matches_known_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample bytes.txt"
            path.write_bytes(b"abc")
            result = cli("sha256", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.strip(),
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
        )

    def test_sha256_empty_and_binary_match_raw_bytes(self):
        fixtures = {
            "empty": b"",
            "binary": b"\x00\xff\xfe\x80binary\x00",
        }
        with tempfile.TemporaryDirectory() as directory:
            for name, data in fixtures.items():
                with self.subTest(fixture=name):
                    path = Path(directory) / name
                    path.write_bytes(data)
                    result = cli("sha256", path)
                    expected = hashlib.sha256(data).hexdigest()
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stderr, "")
                    self.assertEqual(result.stdout.strip(), expected)

    def test_sha256_stdin_hashes_raw_bytes(self):
        data = b"\x00\x80binary\xff payload"
        result = subprocess.run(
            [sys.executable, "-m", "open_dev_toolkit", "sha256", "-"],
            cwd=ROOT, input=data, capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(
            result.stdout.decode().strip(),
            hashlib.sha256(data).hexdigest(),
        )

    def test_sha256_expect_with_stdin(self):
        data = b"streamed bytes"
        expected = hashlib.sha256(data).hexdigest()
        result = subprocess.run(
            [sys.executable, "-m", "open_dev_toolkit", "sha256", "-", "--expect", expected],
            cwd=ROOT, input=data, capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(result.stdout.decode().strip(), expected)
        mismatch = subprocess.run(
            [sys.executable, "-m", "open_dev_toolkit", "sha256", "-", "--expect", "0" * 64],
            cwd=ROOT, input=data, capture_output=True, check=False,
        )
        self.assertEqual(mismatch.returncode, 1)
        self.assertIn("mismatch", mismatch.stderr.decode().lower())

    def test_sha256_expect_match_and_case_insensitive(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.txt"
            path.write_bytes(b"abc")
            expected = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
            for digest in (expected, expected.upper()):
                with self.subTest(digest=digest[:8]):
                    result = cli("sha256", path, "--expect", digest)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), expected)

    def test_sha256_expect_mismatch_exits_1(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.txt"
            path.write_bytes(b"abc")
            result = cli("sha256", path, "--expect", "0" * 64)
        self.assertEqual(result.returncode, 1)
        self.assertIn("mismatch", result.stderr.lower())

    def test_sha256_expect_rejects_malformed_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.txt"
            path.write_bytes(b"abc")
            for bad in ("xyz", "a" * 63, "g" * 64):
                with self.subTest(bad=bad[:8]):
                    result = cli("sha256", path, "--expect", bad)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("64 hexadecimal", result.stderr)

    def test_missing_file_reports_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.txt"
            result = cli("sha256", path)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("missing.txt", result.stderr)

    def test_text_stats_counts_unicode_and_unterminated_last_line(self):
        result = cli("text-stats", "-", input_text="café\nchat noir")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Lines: 2\nWords: 3\nCharacters: 14\n")

    def test_text_stats_normalizes_crlf_in_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "windows.txt"
            path.write_bytes(b"alpha beta\r\n\r\ngamma")
            result = cli("text-stats", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Lines: 3\nWords: 3\nCharacters: 17\n")

    def test_text_stats_rejects_invalid_utf8_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.txt"
            path.write_bytes(b"valid text\n\xff\n")
            result = cli("text-stats", path)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertTrue(result.stderr.startswith("text-stats:"), result.stderr)
        self.assertIn("utf-8", result.stderr.lower())
        self.assertIn("decode", result.stderr.lower())
        self.assertNotIn("Traceback", result.stderr)

    def test_text_stats_whitespace_boundaries(self):
        # Words are separated by any Unicode whitespace, so a tab and consecutive
        # spaces each count as one boundary. A blank line adds a line but no word.
        sample = "one\ttwo  three\n\nfour"
        result = cli("text-stats", "-", input_text=sample)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout, "Lines: 3\nWords: 4\nCharacters: 20\n")

    def test_text_stats_handles_empty_input(self):
        result = cli("text-stats", "-", input_text="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Lines: 0\nWords: 0\nCharacters: 0\n")

    def test_text_stats_json_output(self):
        result = cli("text-stats", "-", "--json", input_text="café\nchat noir")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        payload = json.loads(result.stdout)
        self.assertEqual(payload, {"lines": 2, "words": 3, "characters": 14})
        self.assertTrue(all(isinstance(v, int) for v in payload.values()))

    def test_text_stats_json_empty_input(self):
        result = cli("text-stats", "-", "--json", input_text="")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            json.loads(result.stdout),
            {"lines": 0, "words": 0, "characters": 0},
        )

    def test_line_endings_counts_mixed_endings_without_changing_file(self):
        source = b"a\r\nb\nc\rd\r\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mixed.txt"
            path.write_bytes(source)
            file_result = cli("line-endings", path)
            self.assertEqual(path.read_bytes(), source)
        stdin_result = cli("line-endings", "-", input_bytes=source)

        self.assertEqual(file_result.returncode, 0, file_result.stderr)
        self.assertEqual(stdin_result.returncode, 0, stdin_result.stderr)
        self.assertEqual(file_result.stdout, "LF: 1\nCRLF: 2\nCR: 1\n")
        self.assertEqual(stdin_result.stdout.decode().splitlines(), file_result.stdout.splitlines())

    def test_line_endings_counts_zero_for_unterminated_text(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "unterminated.txt"
            path.write_bytes(b"abc")
            result = cli("line-endings", path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "LF: 0\nCRLF: 0\nCR: 0\n")

    def test_line_endings_reports_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.txt"
            result = cli("line-endings", path)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("line-endings:", result.stderr)
        self.assertIn("missing.txt", result.stderr)

    def test_csv_decodes_doubled_quotes_and_preserves_neighbor(self):
        source = 'quote,neighbor\n"She said ""hi""",keep\n'
        result = cli("csv-to-json", "-", input_text=source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        records = json.loads(result.stdout)
        self.assertEqual(
            records,
            [{"quote": 'She said "hi"', "neighbor": "keep"}],
        )
        decoded = records[0]["quote"]
        self.assertEqual(decoded, 'She said "hi"')
        self.assertEqual([i for i, ch in enumerate(decoded) if ch == '"'], [9, 12])
        self.assertEqual(records[0]["neighbor"], "keep")
        
    def test_json_get_extracts_values(self):
        document = {
            "users": ["Rahul", "Amit"],
            "a/b": 100,
            "m~n": 200,
            "": {"name": "Devansh"}
        }

        cases = [
            ("", document),
            ("/users", ["Rahul", "Amit"]),
            ("/users/0", "Rahul"),
            ("/users/1", "Amit"),
            ("/a~1b", 100),
            ("/m~0n", 200),
            ("/", {"name": "Devansh"}),
            ("//name", "Devansh")
        ]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "document.json"
            path.write_text(json.dumps(document), encoding="utf-8")

            for pointer, expected in cases:
                with self.subTest(pointer=pointer):
                    result = cli("json-get", path, pointer)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(json.loads(result.stdout), expected)
    def test_jsonl_to_json_non_object_values(self):
        source = 'null\ntrue\n3\n"hello"\n[1,2]\n'
        result = cli("jsonl-to-json", "-", input_text=source)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            json.loads(result.stdout),
            [None, True, 3, "hello", [1, 2]],
        )


    def test_json_get_rejects_nonfinite_output(self):
        for value in ("NaN", "Infinity", "-Infinity", "1e400"):
            for pointer in ("", "/items"):
                with self.subTest(value=value, pointer=pointer):
                    source = '{"items": [' + value + ']}'
                    result = cli("json-get", "-", pointer, input_text=source)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("json-get:", result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_json_get_rejects_invalid_pointers(self):
        document = {
            "users": ["Rahul", "Amit"],
            "a/b": 100
        }

        invalid_pointers = [
            "/missing",
            "/users/-1",
            "/users/01",
            "/users/+1",
            "/users/10",
            "/users/abc",
            "/users/-",
            "/users/0/name",
            "/a~2b",
            "/a~",
            "users/0"
        ]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "document.json"
            path.write_text(json.dumps(document), encoding="utf-8")

            for pointer in invalid_pointers:
                with self.subTest(pointer=pointer):
                    result = cli("json-get", path, pointer)
                    self.assertNotEqual(result.returncode, 0)


    def test_json_get_reports_pointer_errors_without_traceback(self):
        cases = (
            ("missing key", "/missing", "Key 'missing' not found"),
            ("invalid array index", "/users/abc", "Invalid array index 'abc'"),
            ("invalid escape", "/a~2b", "Invalid escape sequence"),
        )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "document.json"
            path.write_text(json.dumps({"users": ["Rahul", "Amit"]}), encoding="utf-8")

            for description, pointer, message in cases:
                with self.subTest(case=description):
                    result = cli("json-get", path, pointer)
                    self.assertEqual(result.returncode, 1)
                    self.assertEqual(result.stdout, "")
                    self.assertIn("json-get:", result.stderr)
                    self.assertIn(message, result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_jsonl_to_json_valid_input(self):
        source = '{"id": 1, "name": "Alice"}\n{"id": 2, "name": "Bob"}\n'
        result = cli("jsonl-to-json", "-", input_text=source)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            json.loads(result.stdout),
            [
                {"id": 1, "name": "Alice"},
                {"id": 2, "name": "Bob"},
            ],
        )
        
    def test_jsonl_to_json_malformed_input(self):
        source = '{"id": 1}\n{"id": }\n{"id": 3}\n'
        result = cli("jsonl-to-json", "-", input_text=source)

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("line 2", result.stderr)

    def test_jsonl_to_json_reports_physical_line_number(self):
        source = '{"id": 1}\n\n{"id": 2}\ninvalid_json\n'
        result = cli("jsonl-to-json", "-", input_text=source)

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("line 4", result.stderr)
    
    def test_jsonl_to_json_rejects_nonfinite_numbers(self):
        source = '{"id": 1}\n\n{"value": NaN}\n'
        result = cli("jsonl-to-json", "-", input_text=source)

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("line 3", result.stderr)

    def test_jsonl_to_json_rejects_infinity_inside_containers(self):
        source = '{"id": 1}\n\n[Infinity]\n'
        result = cli("jsonl-to-json", "-", input_text=source)

        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("line 3", result.stderr)

    def test_jsonl_to_json_utf8_input(self):
        source = '{"name": "José"}\n{"name": "Zoë"}\n'
        result = cli("jsonl-to-json", "-", input_text=source)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(
            json.loads(result.stdout),
            [{"name": "José"}, {"name": "Zoë"}],
        )

    def test_jsonl_to_json_reads_utf8_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "records.jsonl"
            path.write_text('{"name": "José"}\n{"name": "Zoë"}\n', encoding="utf-8")
            result = cli("jsonl-to-json", path)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("José", result.stdout)
        self.assertEqual(
            json.loads(result.stdout),
            [{"name": "José"}, {"name": "Zoë"}],
        )

    def test_jsonl_to_json_blank_only_file_outputs_empty_array(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "blank.jsonl"
            path.write_text("\n  \n\t\n\n", encoding="utf-8")
            result = cli("jsonl-to-json", path)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout), [])
