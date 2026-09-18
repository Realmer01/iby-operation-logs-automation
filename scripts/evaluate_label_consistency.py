"""Does the same process keep the same label when the work is NOT contiguous?

The README names "work is not contiguous" as the first difficulty of Step 1:
a person starts a process, switches away, and resumes it later. The
deliverable's second scored criterion is "whether the same process
consistently receives the same label" - so the hardest version of that
question is whether the *pieces of one interrupted execution* all come out
with the same label.

Dataset A's ground truth links those pieces via `split_id`. This script
measures, across all 63 sessions:
  - how common non-contiguous executions actually are, and
  - what fraction of them get a single consistent label from our pipeline.

Boundaries are never merged across a suspension: each piece is emitted as
its own segment, which is what the deliverable format expects (one line
per contiguous stretch, same label reused). So this metric, not the
boundary F1, is what says whether interrupted work is handled.
"""
import sys, os
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions, load_session_events, gt_executions
from segmenter import build_segments
from labeler import cluster_segments, name_clusters

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_a")


def best_overlapping_label(segments, labels_by_id, start, end):
    best, best_ov = None, 0.0
    for s in segments:
        ov = (min(s["end"], end) - max(s["start"], start)).total_seconds()
        if ov > best_ov:
            best_ov, best = ov, s
    return labels_by_id.get(id(best)) if best is not None else None


def main():
    sessions = list_sessions(DATASET_DIR)

    per_session = {}
    pooled = []
    for sid in sessions:
        events = load_session_events(DATASET_DIR, sid)
        if not events:
            continue
        segments = build_segments(events)
        per_session[sid] = segments
        pooled.extend(segments)

    # Labels must be assigned globally - the same process recurring in a
    # different session has to land on the same label for this to mean
    # anything, so clustering pools every session's segments at once.
    cluster_ids = cluster_segments(pooled)
    names = name_clusters(pooled, cluster_ids)
    labels_by_id = {id(s): n for s, n in zip(pooled, names)}

    total_execs = 0
    split_pieces = 0
    examined = 0
    consistent = 0

    for sid, segments in per_session.items():
        execs = gt_executions(DATASET_DIR, sid)
        total_execs += len(execs)

        by_split = defaultdict(list)
        for ex in execs:
            if ex.get("split_id"):
                split_pieces += 1
                by_split[ex["split_id"]].append(ex)

        for _, pieces in by_split.items():
            if len(pieces) < 2:
                continue
            got = [best_overlapping_label(segments, labels_by_id,
                                          p["start_ts"], p["end_ts"]) for p in pieces]
            got = [g for g in got if g is not None]
            if len(got) < 2:
                continue
            examined += 1
            if len(set(got)) == 1:
                consistent += 1

    print(f"sessions: {len(per_session)}   ground-truth executions: {total_execs}")
    print(f"executions carrying a split_id (interrupted work): {split_pieces} "
          f"({100 * split_pieces / total_execs:.1f}%)")
    print(f"multi-piece splits with pieces resolvable to segments: {examined}")
    if examined:
        print(f"splits where every piece got the SAME label: {consistent} "
              f"({100 * consistent / examined:.1f}%)")


if __name__ == "__main__":
    main()
