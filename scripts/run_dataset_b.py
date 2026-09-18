"""Apply the frozen segmenter + labeler to Dataset B, producing segments.jsonl
at the repo root in the exact required schema:
  {"session_id", "start", "end", "label"}
"""
import sys, os, json
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions, load_session_events
from segmenter import build_segments
from labeler import cluster_segments, name_clusters

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_b")
OUT_PATH = os.path.join(os.path.dirname(__file__), "..", "segments.jsonl")


def main():
    sessions = list_sessions(DATASET_DIR)
    print(f"{len(sessions)} sessions in dataset_b")

    all_segments = []
    session_of = []
    for sid in sessions:
        events = load_session_events(DATASET_DIR, sid)
        if not events:
            print(f"  {sid}: no events, skipping")
            continue
        segments = build_segments(events)
        print(f"  {sid}: {len(events)} events -> {len(segments)} segments")
        for seg in segments:
            all_segments.append(seg)
            session_of.append(sid)

    print(f"\n{len(all_segments)} total segments across dataset_b, clustering...")
    cluster_ids = cluster_segments(all_segments)
    labels = name_clusters(all_segments, cluster_ids)
    n_clusters = len(set(cluster_ids))
    print(f"{n_clusters} distinct clusters -> {len(set(labels))} distinct labels")
    for name, count in sorted(Counter(labels).items(), key=lambda kv: -kv[1]):
        print(f"  {count:>4}  {name}")

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        for seg, sid, label in zip(all_segments, session_of, labels):
            record = {
                "session_id": sid,
                "start": seg["start"].isoformat().replace("+00:00", "Z"),
                "end": seg["end"].isoformat().replace("+00:00", "Z"),
                "label": label,
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"wrote {len(all_segments)} lines to {OUT_PATH}")


if __name__ == "__main__":
    main()
