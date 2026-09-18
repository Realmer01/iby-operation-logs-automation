"""Load and merge events for a session across its chunks, in chronological order."""
import json
import os
from datetime import datetime, timezone


def _parse_iso(ts):
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return datetime.fromisoformat(ts)


def list_sessions(dataset_dir):
    return sorted(
        d for d in os.listdir(dataset_dir)
        if d.startswith("ses_") and os.path.isdir(os.path.join(dataset_dir, d))
    )


def list_chunks(dataset_dir, session_id):
    sdir = os.path.join(dataset_dir, session_id)
    chunks = sorted(
        d for d in os.listdir(sdir)
        if d.startswith("chunk_") and os.path.isdir(os.path.join(sdir, d))
    )
    return chunks


def load_session_events(dataset_dir, session_id):
    """Return all events for a session across all its chunks, sorted by timestamp_ms."""
    events = []
    for chunk_id in list_chunks(dataset_dir, session_id):
        path = os.path.join(dataset_dir, session_id, chunk_id, "events.jsonl")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                e = json.loads(line)
                events.append(e)
    events.sort(key=lambda e: e["timestamp_ms"])
    return events


def load_gt_manifest(dataset_dir, session_id):
    path = os.path.join(dataset_dir, session_id, "gt_manifest.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def gt_executions(dataset_dir, session_id):
    """Flatten gt_manifest.json into a list of (code, family_name, case_id, start_ts, end_ts).

    Deliberately reads gt_manifest.json's pre-aggregated executions list
    rather than parsing raw gt.jsonl events: DATA_SCHEMA.md documents that
    gt.jsonl sometimes emits duplicate process_started events and that
    process_switched_out doesn't always pair with every start, and says
    to "verify consistency yourself before relying on it." gt_manifest.json
    is already that verified, deduplicated summary, so calibration here
    is built on it directly instead of re-deriving (and re-risking) the
    same reconciliation the manifest already did.
    """
    manifest = load_gt_manifest(dataset_dir, session_id)
    out = []
    for proc in manifest.get("processes", []):
        for ex in proc.get("executions", []):
            if not ex.get("start_ts") or not ex.get("end_ts"):
                continue
            out.append({
                "code": proc["code"],
                "family_name": proc["family_name"],
                "domain": proc.get("domain"),
                "case_id": ex.get("case_id"),
                "start_ts": _parse_iso(ex["start_ts"]),
                "end_ts": _parse_iso(ex["end_ts"]),
                "variant": ex.get("variant"),
                "continues_from_prev": ex.get("continues_from_prev"),
                "continues_to_next": ex.get("continues_to_next"),
                # Links the pieces of a single execution that was suspended
                # and resumed later - the README's "work is not contiguous"
                # difficulty. Pieces of one split share a split_id.
                "split_id": ex.get("split_id"),
            })
    out.sort(key=lambda x: x["start_ts"])
    return out
