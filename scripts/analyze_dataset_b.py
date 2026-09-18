"""Step 2: aggregate segments.jsonl into per-label stats for the automation
candidate ranking (frequency, time consumed, sessions/people involved,
variant spread within a label).
"""
import sys, os, json
from collections import defaultdict
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

SEGMENTS_PATH = os.path.join(os.path.dirname(__file__), "..", "segments.jsonl")


def parse_ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def main():
    recs = []
    with open(SEGMENTS_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))

    by_label = defaultdict(list)
    for r in recs:
        by_label[r["label"]].append(r)

    rows = []
    for label, items in by_label.items():
        durs = [(parse_ts(r["end"]) - parse_ts(r["start"])).total_seconds() for r in items]
        sessions = set(r["session_id"] for r in items)
        rows.append({
            "label": label,
            "count": len(items),
            "total_time_s": sum(durs),
            "avg_time_s": sum(durs) / len(durs),
            "n_sessions": len(sessions),
            "sessions": sorted(sessions),
        })

    rows.sort(key=lambda r: -r["total_time_s"])

    print(f"{len(recs)} total segments, {len(by_label)} labels\n")
    width = max(len(r["label"]) for r in rows) + 2 if rows else 14
    print(f"{'label':<{width}}{'count':>6}{'sessions':>10}{'total_min':>11}{'avg_s':>8}")
    for r in rows:
        print(f"{r['label']:<{width}}{r['count']:>6}{r['n_sessions']:>10}"
              f"{r['total_time_s']/60:>11.1f}{r['avg_time_s']:>8.1f}")

    total_time = sum(r["total_time_s"] for r in rows)
    print(f"\ntotal segmented time: {total_time/60:.1f} min across {len(recs)} segments")

    out_path = os.path.join(os.path.dirname(__file__), "..", "report", "step2_label_stats.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    print(f"\nwrote {out_path}")


if __name__ == "__main__":
    main()
