"""One more quick check: does unioning burst-end boundaries with hub-app-entry
boundaries beat burst-alone (F1 0.521)? Fixed params from the burst grid
search winner (gap=0.5, min_len=3, merge_eps=5.0)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from loader import list_sessions, load_session_events, gt_executions
from segmenter import event_dt, runs, detect_hub_app
from check_burst_signal import find_burst_ends_param, merge_close

DATASET_DIR = os.path.join(os.path.dirname(__file__), "..", "dataset_a")
TOLERANCE_S = 3.0


def hub_entry_times(events):
    hub_app = detect_hub_app(events)
    r = runs(events)
    times = []
    for idx, run in enumerate(r):
        if run["app"] == hub_app and idx > 0 and r[idx - 1]["app"] != hub_app:
            times.append(run["start_t"])
    return times


def main():
    sessions = list_sessions(DATASET_DIR)
    cache = []
    for sid in sessions:
        events = load_session_events(DATASET_DIR, sid)
        execs = gt_executions(DATASET_DIR, sid)
        if not events or not execs:
            continue
        cache.append((events, [ex["start_ts"] for ex in execs]))

    for merge_eps in (3.0, 5.0, 8.0):
        total_true = total_pred = total_matched = 0
        for events, true_starts in cache:
            burst = find_burst_ends_param(events, 0.5, 3)
            hub = hub_entry_times(events)
            pred = merge_close(burst + hub, merge_eps)

            total_true += len(true_starts)
            total_pred += len(pred)
            matched_pred = set()
            for t in true_starts:
                for pi, p in enumerate(pred):
                    if pi in matched_pred:
                        continue
                    if abs((t - p).total_seconds()) <= TOLERANCE_S:
                        matched_pred.add(pi)
                        total_matched += 1
                        break

        precision = total_matched / total_pred if total_pred else 0
        recall = total_matched / total_true if total_true else 0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0
        print(f"merge_eps={merge_eps}: precision={precision:.3f} recall={recall:.3f} f1={f1:.3f} "
              f"(true={total_true} pred={total_pred} matched={total_matched})")


if __name__ == "__main__":
    main()
