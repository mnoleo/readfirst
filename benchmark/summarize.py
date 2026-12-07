#!/usr/bin/env python3
"""Summarize results_*.json: how often does the buggy-change hunk land near the top?"""
import glob, json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
rows = []
for f in sorted(glob.glob(os.path.join(here, "results_*.json"))):
    rows += json.load(open(f))
rows = [r for r in rows if r["hunks"] >= 3]   # a ranking only means something with a few hunks
def stats(key):
    n = len(rows)
    hit1 = sum(r[key] <= 1.5 for r in rows) / n
    hit3 = sum(r[key] <= 3 for r in rows) / n
    norm = sum((r[key] - 1) / (r["hunks"] - 1) for r in rows) / n   # 0 = top, 0.5 = random
    return hit1, hit3, norm
rand1 = sum(1 / r["hunks"] for r in rows) / len(rows)
rand3 = sum(min(3, r["hunks"]) / r["hunks"] for r in rows) / len(rows)
print(f"cases (changes with >=3 hunks that later got a bug fix): {len(rows)}")
print(f"{'method':<22}{'top 1':>8}{'top 3':>8}{'avg position (0=top, .5=random)':>34}")
print(f"{'random order':<22}{rand1:>8.0%}{rand3:>8.0%}{0.5:>34.2f}")
for name, key in (("biggest hunk first", "rank_biggest_first"), ("ReadFirst rules", "rank")):
    a, b, c = stats(key)
    print(f"{name:<22}{a:>8.0%}{b:>8.0%}{c:>34.2f}")


print("\nper project (click was used for tuning; flask and requests were held out):")
for f in sorted(glob.glob(os.path.join(here, "results_*.json"))):
    rr = [r for r in json.load(open(f)) if r["hunks"] >= 3]
    n = len(rr)
    t3 = lambda k: sum(r[k] <= 3 for r in rr) / n
    print(f"  {os.path.basename(f)[8:-5]:<9} cases={n:<4} top3: random {sum(min(3,r['hunks'])/r['hunks'] for r in rr)/n:.0%}  biggest-first {t3('rank_biggest_first'):.0%}  ReadFirst {t3('rank'):.0%}")
