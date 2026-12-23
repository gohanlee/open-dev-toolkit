# Open Dev Toolkit

A collection of small, read-only command-line utilities for inspecting and transforming local development files. Requires Python 3.11 or newer. The toolkit uses Python's standard library and runs directly from a checkout.

**New to open source?** [Pick a good first issue](https://github.com/gohanlee/open-dev-toolkit/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22) or [ask for help getting started](https://github.com/gohanlee/open-dev-toolkit/discussions/25).

## Quick start

Clone this repository and run the commands from its root. On systems where the Python command is `python3` or `py -3`, substitute that command for `python`.

```sh
git clone https://github.com/gohanlee/open-dev-toolkit.git
cd open-dev-toolkit
python -m open_dev_toolkit --help
python -m unittest -v
```

### Windows PowerShell quick start

Open PowerShell and check that Python 3.11 or newer is installed:

```powershell
py -3 --version
```

Clone the repository and navigate to its root directory:

```powershell
git clone https://github.com/gohanlee/open-dev-toolkit.git
cd open-dev-toolkit
py -3 -m open_dev_toolkit --help
```

To work with file paths containing spaces, enclose the path in double quotes. For example, create a sample text file and inspect it:

```powershell
Set-Content -Path "sample input.txt" -Value "Hello world" -Encoding ascii
py -3 -m open_dev_toolkit text-stats "sample input.txt"
```

Run the test suite from the repository root:

```powershell
py -3 -m unittest -v
```
---
| Command | Use it to | Example |
| --- | --- | --- |
| `json-format` | Pretty-print JSON with a configurable indent of 0–8 spaces or `--compact` single-line output | `python -m open_dev_toolkit json-format config.json --indent 4` |
| `csv-to-json` | Convert a CSV header and rows into an array of JSON objects | `python -m open_dev_toolkit csv-to-json records.csv` |
| `sha256` | Print the hexadecimal SHA-256 digest of a file (or of stdin bytes with `-`), optionally verifying it with `--expect` (exit 1 on mismatch) | `python -m open_dev_toolkit sha256 release.zip --expect ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad` |
| `text-stats` | Count logical lines, whitespace-separated words, and Unicode characters | `python -m open_dev_toolkit text-stats notes.txt` |
| `line-endings` | Count LF, CRLF, and CR line endings in a file or standard input | `python -m open_dev_toolkit line-endings notes.txt` |
| `jsonl-to-json` | Combine JSON Lines records into one array | `python -m open_dev_toolkit jsonl-to-json orders.jsonl` |
| `json-get` | JSON Pointer lookup from a file | `python -m open_dev_toolkit json-get config.json "/users/0/name"` |

`json-format`, `csv-to-json`, and `text-stats` read UTF-8 text. Pass `-` as the filename to read from standard input. A UTF-8 byte-order mark at the start of a CSV file or of CSV piped through standard input is accepted and dropped. Text counts include whitespace and normalize CRLF and CR line endings when reading files.

Pass `--sort-keys` to `json-format` to sort object keys, including nested keys, in either output style. Without the flag, object keys keep their input order. Array elements always keep their input order.

Commands print to standard output. Redirect output to a separate file when you want to keep the result. Exit codes are 0 for success, 1 for input or processing errors, and 2 for invalid command arguments. For malformed CSV quoting, `csv-to-json` reports the last physical line read on standard error.

## JSON Pointer example

If the selected value contains a non-finite number, the command exits with code 1 and leaves standard output empty so downstream tools never receive invalid JSON.

Save this sample as `config.json`:

```json
{"users": [{"name": "Ada"}]}
```

Run the command from the table:

```sh
python -m open_dev_toolkit json-get config.json "/users/0/name"
```

Expected output:

```text
"Ada"
```

JSON Pointer uses forward slashes to separate object keys and array indexes.

Within a key, encode `/` as `~1` and `~` as `~0`. Save `{"a/b": 7, "m~n": 8}` as `keys.json`.

```sh
python -m open_dev_toolkit json-get keys.json "/a~1b"
# Expected output: 7

python -m open_dev_toolkit json-get keys.json "/m~0n"
# Expected output: 8
```

## JSON Lines to an array

Save these two records in a UTF-8 file named `orders.jsonl`. Each record
occupies one line. The converter skips blank lines.

```jsonl
{"item":"tea","count":2}

{"item":"café","count":1}
```

```sh
python -m open_dev_toolkit jsonl-to-json orders.jsonl
```

The command prints one JSON array in input order.

```json
[
  {
    "item": "tea",
    "count": 2
  },
  {
    "item": "café",
    "count": 1
  }
]
```

## CSV to JSON example

Save this sample as `records.csv`.

```csv
id,nickname,note
007,,"red, blue"
```

Run `python -m open_dev_toolkit csv-to-json records.csv` to produce this JSON.

```json
[
  {
    "id": "007",
    "nickname": "",
    "note": "red, blue"
  }
]
```

The first row supplies the JSON keys. Header names must be unique and contain
at least one non-whitespace character. The command skips empty lines between
records. Each data row must have the same number of fields as the header.

Cell values stay strings, so `007` keeps its leading zeros and the empty cell
becomes `""`. The quoted comma stays inside the `note` value. Pass
`--delimiter ';'` for semicolon-separated input.

## Tab-separated (TSV) example

A TSV file is CSV with a tab delimiter. Save this sample as `team.tsv` (the
columns are separated by real tabs):

```text
name	role	city
Ava	admin	Recife
Bo	viewer	São Paulo
```

In Bash or Zsh, `$'\t'` is a literal tab:

```sh
python -m open_dev_toolkit csv-to-json team.tsv --delimiter $'\t'
```

In PowerShell, use a double-quoted backtick-t escape instead:

```powershell
py -3 -m open_dev_toolkit csv-to-json team.tsv --delimiter "`t"
```

Both commands produce:

```json
[
  {
    "name": "Ava",
    "role": "admin",
    "city": "Recife"
  },
  {
    "name": "Bo",
    "role": "viewer",
    "city": "S\u00e3o Paulo"
  }
]
```

The delimiter must be exactly one character other than a newline or a quote,
so a tab is accepted and `--delimiter '||'` is rejected with exit code 2.

To export selected columns, repeat `--column` in the order you want. For the sample above, this writes `note` first and `id` second. Use exact header names. Unknown or repeated names produce an error.

```sh
python -m open_dev_toolkit csv-to-json records.csv --column note --column id
```

## Standard input examples

Every command that takes a filename also accepts `-`, which reads from standard input instead. This lets you pipe one command into another without a temporary file. The examples below are run in Bash; the PowerShell equivalents follow.

Pretty-print JSON straight from another command, here with a two-space indent:

```sh
printf '{"b":2,"a":[1,2]}' | python -m open_dev_toolkit json-format - --indent 2
```

```text
{
  "b": 2,
  "a": [
    1,
    2
  ]
}
```

Count lines, words and characters of text produced on the fly:

```sh
printf 'one two\nthree\n' | python -m open_dev_toolkit text-stats -
```

```text
Lines: 2
Words: 3
Characters: 14
```

In PowerShell, `Write-Output` is the equivalent producer (`echo` is an alias for it), and one string per line is the reliable input:

```powershell
'{"b":2,"a":[1,2]}' | py -3 -m open_dev_toolkit json-format - --indent 2
'one two', 'three' | py -3 -m open_dev_toolkit text-stats -
```

In PowerShell (measured on PowerShell 7.7.1): the json example prints the same indented object as Bash, and the text-stats one prints `Lines: 2`, `Words: 3`, `Characters: 14`. A single string with backtick newlines (`"one two`nthree`n"`) is counted as `Lines: 3`, `Characters: 15`, because PowerShell's native pipeline appends a newline to each string it sends -- and text-stats counts that newline as a character. Passing one string per line avoids it.

## Line endings example

Create a sample file with mixed line endings and inspect it.

```sh
printf 'a\r\nb\nc\rd\r\n' > mixed.txt
python -m open_dev_toolkit line-endings mixed.txt
printf 'a\r\nb\nc\rd\r\n' | python -m open_dev_toolkit line-endings -
```

```text
LF: 1
CRLF: 2
CR: 1
```

The command reads the file or standard input as bytes and leaves files
unchanged. Each CRLF sequence counts once in the CRLF total. LF and CR count
standalone endings.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) to pick a starter issue, run the tests, and open a pull request from your fork.

## License

[MIT](LICENSE)
