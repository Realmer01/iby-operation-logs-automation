"""Check whether rapid app_switch bursts (many switches within a very short
window - looks like alt-tab/window-cycling noise) line up with gt boundaries
better than the hub-app-run signal did.

A "burst" = a maximal run of app_switch events where consecutive gaps are
below BURST_GAP_S. Candidate boundary = the timestamp right after a burst
ends (i.e. when the person settles into an app and starts real work).
"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions, load_session_events, gt_executions
from segmenter import event_dt

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_a")
BURST_GAP_S = 0.3
MIN_BURST_LEN = 3
TOLERANCE_S = 3.0


def find_burst_ends(events):
    ends = []
    i = 0
    n = len(events)
    while i < n:
        if events[i]["event_type"] != "app_switch":
            i += 1
            continue
        j = i
        while j + 1 < n and events[j + 1]["event_type"] == "app_switch" and \
                (event_dt(events[j + 1]) - event_dt(events[j])).total_seconds() <= BURST_GAP_S:
            j += 1
        burst_len = j - i + 1
        if burst_len >= MIN_BURST_LEN:
            ends.append(event_dt(events[j]))
        i = j + 1
    return ends


def merge_close(times, eps_s):
    if not times:
        return []
    times = sorted(times)
    merged = [times[0]]
    for t in times[1:]:
        if (t - merged[-1]).total_seconds() < eps_s:
            continue
        merged.append(t)
    return merged


def find_burst_ends_param(events, burst_gap_s, min_burst_len):
    ends = []
    i = 0
    n = len(events)
    while i < n:
        if events[i]["event_type"] != "app_switch":
            i += 1
            continue
        j = i
        while j + 1 < n and events[j + 1]["event_type"] == "app_switch" and \
                (event_dt(events[j + 1]) - event_dt(events[j])).total_seconds() <= burst_gap_s:
            j += 1
        burst_len = j - i + 1
        if burst_len >= min_burst_len:
            ends.append(event_dt(events[j]))
        i = j + 1
    return ends


def evaluate_cached(cache, burst_gap_s, min_burst_len, merge_eps_s, tolerance_s=TOLERANCE_S):
    total_true = 0
    total_pred = 0
    total_matched = 0

    for events, true_starts in cache:
        pred = merge_close(find_burst_ends_param(events, burst_gap_s, min_burst_len), merge_eps_s)

        total_true += len(true_starts)
        total_pred += len(pred)

        matched_pred = set()
        matched_true = 0
        for t in true_starts:
            for pi, p in enumerate(pred):
                if pi in matched_pred:
                    continue
                if abs((t - p).total_seconds()) <= tolerance_s:
                    matched_pred.add(pi)
                    matched_true += 1
                    break
        total_matched += matched_true

    precision = total_matched / total_pred if total_pred else 0
    recall = total_matched / total_true if total_true else 0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0
    return precision, recall, f1, total_true, total_pred, total_matched


def main():
    sessions = list_sessions(DATASET_DIR)
    print(f"loading {len(sessions)} sessions once...")
    cache = []
    for sid in sessions:
        events = load_session_events(DATASET_DIR, sid)
        execs = gt_executions(DATASET_DIR, sid)
        if not events or not execs:
            continue
        cache.append((events, [ex["start_ts"] for ex in execs]))
    print(f"cached {len(cache)} sessions, running grid search...")

    grid = []
    for gap in (0.5, 0.8, 1.2):
        for min_len in (3, 4, 5, 6, 8):
            for merge_eps in (3.0, 5.0, 8.0, 12.0, 16.0):
                p, r, f1, nt, npd, nm = evaluate_cached(cache, gap, min_len, merge_eps)
                grid.append((f1, gap, min_len, merge_eps, p, r, nt, npd, nm))
    grid.sort(reverse=True)
    print("top configs (f1, burst_gap_s, min_burst_len, merge_eps_s, precision, recall, n_true, n_pred, n_matched):")
    for row in grid[:15]:
        print(row)


if __name__ == "__main__":
    main()
