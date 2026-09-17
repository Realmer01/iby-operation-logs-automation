"""Evaluate label clustering quality against Dataset A's true process_code.

Segments are built with the frozen segmenter, pooled across ALL sessions
(clustering has to work globally, not per-session, since the deliverable
requires the same label for the same process wherever it recurs), then
clustered. Each segment is matched to whichever ground-truth execution
contains its start time, and we report both directions of purity:
  - process purity: for each true process_code, what fraction of its
    segments landed in that code's majority cluster
  - cluster purity: for each cluster, what fraction of its segments belong
    to that cluster's majority process_code
Neither alone tells the full story (a cluster could be "pure" by being a
singleton), so both are reported together with cluster/process counts.
"""
import sys, os
from collections import Counter, defaultdict
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions, load_session_events, gt_executions
from segmenter import build_segments
from labeler import cluster_segments

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_a")


def match_process_code(segment, execs):
    """gt process_code of whichever execution contains this segment's start,
    else the execution whose interval is temporally closest."""
    start = segment["start"]
    for ex in execs:
        if ex["start_ts"] <= start <= ex["end_ts"]:
            return ex["code"]
    if not execs:
        return None
    closest = min(execs, key=lambda ex: min(abs((start - ex["start_ts"]).total_seconds()),
                                             abs((start - ex["end_ts"]).total_seconds())))
    return closest["code"]


def build_all_segments(max_sessions=None):
    sessions = list_sessions(DATASET_DIR)
    if max_sessions:
        sessions = sessions[:max_sessions]
    all_segments = []
    all_codes = []
    for sid in sessions:
        events = load_session_events(DATASET_DIR, sid)
        execs = gt_executions(DATASET_DIR, sid)
        if not events:
            continue
        segments = build_segments(events)
        for seg in segments:
            all_segments.append(seg)
            all_codes.append(match_process_code(seg, execs))
    return all_segments, all_codes


def evaluate(distance_threshold, segments, codes):
    labels = cluster_segments(segments, distance_threshold=distance_threshold)

    by_code = defaultdict(list)
    by_cluster = defaultdict(list)
    for code, lab in zip(codes, labels):
        by_code[code].append(lab)
        by_cluster[lab].append(code)

    def purity(groups):
        total = sum(len(v) for v in groups.values())
        correct = sum(Counter(v).most_common(1)[0][1] for v in groups.values())
        return correct / total if total else 0.0

    process_purity = purity(by_code)   # per true code, majority cluster fraction
    cluster_purity = purity(by_cluster)  # per cluster, majority code fraction
    n_clusters = len(by_cluster)
    n_codes = len(by_code)
    return process_purity, cluster_purity, n_clusters, n_codes


def main():
    print("building segments across all Dataset A sessions...")
    segments, codes = build_all_segments()
    print(f"{len(segments)} segments, {len(set(codes))} distinct true process codes")

    for dt in (0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9):
        pp, cp, nc, ncodes = evaluate(dt, segments, codes)
        print(f"distance_threshold={dt}: process_purity={pp:.3f} cluster_purity={cp:.3f} "
              f"n_clusters={nc} (true n_codes={ncodes})")


if __name__ == "__main__":
    main()
