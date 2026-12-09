#!/usr/bin/env python3
"""Summarize baseline and history-enhanced SZZ benchmark results."""
import glob
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))


def stats(rows, key):
    count = len(rows)
    top1 = sum(row[key] <= 1.5 for row in rows) / count
    top3 = sum(row[key] <= 3 for row in rows) / count
    normalized = sum((row[key] - 1) / (row["hunks"] - 1) for row in rows) / count
    return top1, top3, normalized


def random_rates(rows):
    return (sum(1 / row["hunks"] for row in rows) / len(rows),
            sum(min(3, row["hunks"]) / row["hunks"] for row in rows) / len(rows))


baseline_paths = [path for path in sorted(glob.glob(os.path.join(HERE, "results_*.json")))
                  if not os.path.basename(path).endswith(("-full.json", "-szz.json", "-history.json"))]
baseline = []
for path in baseline_paths:
    with open(path, encoding="utf-8") as fh:
        baseline.extend(json.load(fh))
baseline = [row for row in baseline if row["hunks"] >= 3]
if baseline:
    rand1, rand3 = random_rates(baseline)
    print(f"cases (changes with >=3 hunks that later got a bug fix): {len(baseline)}")
    print(f"{'method':<22}{'top 1':>8}{'top 3':>8}{'avg position (0=top, .5=random)':>34}")
    print(f"{'random order':<22}{rand1:>8.0%}{rand3:>8.0%}{0.5:>34.2f}")
    for name, key in (("biggest hunk first", "rank_biggest_first"), ("ReadFirst rules", "rank")):
        top1, top3, normalized = stats(baseline, key)
        print(f"{name:<22}{top1:>8.0%}{top3:>8.0%}{normalized:>34.2f}")

    print("\nper project (original benchmark results):")
    for path in baseline_paths:
        with open(path, encoding="utf-8") as fh:
            rows = [row for row in json.load(fh) if row["hunks"] >= 3]
        if not rows:
            continue
        top3 = lambda key: sum(row[key] <= 3 for row in rows) / len(rows)
        _, random_top3 = random_rates(rows)
        name = os.path.basename(path)[8:-5]
        print(f"  {name:<9} cases={len(rows):<4} top3: random {random_top3:.0%}  "
              f"biggest-first {top3('rank_biggest_first'):.0%}  ReadFirst {top3('rank'):.0%}")

history_files = [
    ("click (tuning)", "history_results_click-full.json"),
    ("flask (held out)", "history_results_flask-full.json"),
    ("requests (held out)", "history_results_requests-full.json"),
    ("express (held out)", "history_results_express-full.json"),
    ("react (held out)", "history_results_react-full.json"),
    ("vue (held out)", "history_results_vue-full.json"),
]
missing_history_files = [filename for _, filename in history_files
                         if not os.path.exists(os.path.join(HERE, filename))]
history_rows = []
if not missing_history_files:
    for name, filename in history_files:
        with open(os.path.join(HERE, filename), encoding="utf-8") as fh:
            rows = [row for row in json.load(fh)
                    if row["hunks"] >= 3 and "rank_history_cap_3" in row]
        history_rows.append((name, rows))

if history_rows:
    print("\nHistory signal evaluation (hotspot cap selected on click only):")
    print(f"{'project':<14}{'cases':>7}{'ReadFirst':>12}{'+ history':>12}"
          f"{'suggestions':>14}{'later-fix matches':>20}")
    for name, rows in history_rows:
        if not rows:
            print(f"{name:<14}{0:>7}")
            continue
        recs = sum(row["cochange_recommendations"] for row in rows)
        matches = sum(row["cochange_fix_matches"] for row in rows)
        print(f"{name:<14}{len(rows):>7}{sum(r['rank'] <= 3 for r in rows) / len(rows):>11.0%}"
              f"{sum(r['rank_history_cap_3'] <= 3 for r in rows) / len(rows):>11.0%}"
              f"{recs:>14}{matches:>20}")
    click_rows = history_rows[0][1]
    if click_rows:
        print("\nClick hotspot cap comparison:")
        for cap in (1, 3, 5, 10):
            top1, top3, normalized = stats(click_rows, f"rank_history_cap_{cap}")
            print(f"  cap {cap:<3} top 1 {top1:.0%}  top 3 {top3:.0%}  normalized position {normalized:.2f}")
elif missing_history_files:
    print("\nHistory signal evaluation unavailable; missing: " + ", ".join(missing_history_files))
