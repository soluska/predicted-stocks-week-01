#!/usr/bin/env python3
"""Northstar Weekly Equity - sandbox entrypoint for make.fun predicted-stocks-week-01.

Copies the predicted.gg bind proof (PREDICTED.json) into the output
directory after validating its shape. Python 3.13, standard library only.

Behaviour:
  - Source: /bot/PREDICTED.json if present, else PREDICTED.json next to
    this file (local fallback).
  - Destination: /output/PREDICTED.json if /output exists, else
    ./PREDICTED.json in the current working directory.
  - Validation: the file must be a JSON object with a non-empty string
    "handle" and a non-empty string "receipt.signature".
  - The copy is byte-identical to the source on every run and is written
    atomically (tempfile + fsync + os.replace) with mode 0o644 so a
    grader running as another user can read it.
  - --check validates only and prints the handle; it writes nothing.
  - Any argument other than [] or [--check] is an error.
"""

import json
import os
import sys
import tempfile
from pathlib import Path

VERSION = "1.1"
SANDBOX_SOURCE = Path("/bot/PREDICTED.json")
OUTPUT_DIR = Path("/output")
FILENAME = "PREDICTED.json"


def fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


def find_source() -> Path:
    if SANDBOX_SOURCE.is_file():
        return SANDBOX_SOURCE
    return Path(__file__).resolve().parent / FILENAME


def validate(raw: bytes) -> str:
    """Return the handle, or raise ValueError with a clear message."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"PREDICTED.json is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("PREDICTED.json must be a JSON object")
    handle = data.get("handle")
    if not isinstance(handle, str) or not handle.strip():
        raise ValueError('PREDICTED.json "handle" must be a non-empty string')
    receipt = data.get("receipt")
    if not isinstance(receipt, dict):
        raise ValueError('PREDICTED.json "receipt" must be an object')
    signature = receipt.get("signature")
    if not isinstance(signature, str) or not signature.strip():
        raise ValueError(
            'PREDICTED.json "receipt.signature" must be a non-empty string'
        )
    return handle


def write_atomic(destination: Path, raw: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(destination.parent), prefix=".PREDICTED.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(raw)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, destination)
        os.chmod(destination, 0o644)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def main(argv: list[str]) -> int:
    if argv not in ([], ["--check"]):
        return fail("usage: main.py [--check]")
    check_only = argv == ["--check"]

    source = find_source()
    try:
        raw = source.read_bytes()
    except OSError as exc:
        return fail(f"cannot read {source}: {exc}")

    try:
        handle = validate(raw)
    except ValueError as exc:
        return fail(str(exc))

    if check_only:
        print(f"{handle} {VERSION}")
        return 0

    destination = (OUTPUT_DIR if OUTPUT_DIR.is_dir() else Path.cwd()) / FILENAME
    try:
        write_atomic(destination, raw)
    except OSError as exc:
        return fail(f"cannot write {destination}: {exc}")
    print(handle)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
