"""Validate segments.jsonl against the required deliverable schema:
one JSON object per line with session_id/start/end/label, ISO 8601 UTC
timestamps, start < end, and session_id referencing a real dataset_b
session. Exits non-zero on any violation.
"""
import sys, os, json
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions

REQUIRED_KEYS = {"session_id", "start", "end", "label"}
SEGMENTS_PATH = os.path.join(os.path.dirname(__file__), "..", "segments.jsonl")
DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_b")


def parse_iso_utc(s):
    if not s.endswith("Z"):
        raise ValueError(f"timestamp {s!r} does not end with 'Z' (required UTC marker)")
    return datetime.fromisoformat(s[:-1] + "+00:00")


def main():
    valid_sessions = set(list_sessions(DATASET_DIR))
    errors = []
    n_lines = 0

    with open(SEGMENTS_PATH, encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            n_lines += 1
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as e:
                errors.append(f"line {lineno}: invalid JSON ({e})")
                continue

            keys = set(rec.keys())
            if keys != REQUIRED_KEYS:
                errors.append(f"line {lineno}: keys {sorted(keys)} != required {sorted(REQUIRED_KEYS)}")
                continue

            if rec["session_id"] not in valid_sessions:
                errors.append(f"line {lineno}: session_id {rec['session_id']!r} not found in dataset_b")

            try:
                start = parse_iso_utc(rec["start"])
                end = parse_iso_utc(rec["end"])
            except ValueError as e:
                errors.append(f"line {lineno}: {e}")
                continue

            if not (start < end):
                errors.append(f"line {lineno}: start ({rec['start']}) is not before end ({rec['end']})")

            if not isinstance(rec["label"], str) or not rec["label"].strip():
                errors.append(f"line {lineno}: label is empty or not a string")

    print(f"checked {n_lines} lines from {SEGMENTS_PATH}")
    if errors:
        print(f"\n{len(errors)} VALIDATION ERROR(S):")
        for e in errors:
            print(" -", e)
        sys.exit(1)

    print("all lines valid: correct schema, ISO 8601 UTC timestamps, start < end, known session_ids")
    sys.exit(0)


if __name__ == "__main__":
    main()
