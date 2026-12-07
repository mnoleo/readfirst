import json, itertools
def load(n): return [r for r in json.load(open(f"results_{n}.json")) if r["hunks"] >= 3]
def evaluate(rows, a, cap, b, w):
    top3 = pos = 0
    for r in rows:
        sc = [w * h["s"] + a * min(h["size"], cap) + b * min(h["cf"], 10) for h in r["hunk_feats"]]
        t = next(i for i, h in enumerate(r["hunk_feats"]) if h["t"])
        rank = 1 + sum(x > sc[t] for x in sc) + (sum(x == sc[t] for x in sc) - 1) / 2
        top3 += rank <= 3; pos += (rank - 1) / (len(sc) - 1)
    return top3 / len(rows), pos / len(rows)
tune, held = load("click"), load("flask") + load("requests")
grid = [(a, cap, b, w) for a in (0, .25, .5, 1) for cap in (20, 40, 80) for b in (0, .5, 1, 2) for w in (0, .5, 1)]
best = sorted(grid, key=lambda g: evaluate(tune, *g)[1])[:5]
print("tuned on click only (a=size weight, cap, b=control-flow weight, w=rule weight)")
for g in best: print(g, "click %.0f%% / %.2f" % tuple(x * (100 if i == 0 else 1) for i, x in enumerate(evaluate(tune, *g))))
g = best[0]
print("held-out flask+requests:  chosen", g, "-> top3 %.0f%%, position %.2f" % (100 * evaluate(held, *g)[0], evaluate(held, *g)[1]))
print("held-out current v0.3 (size bonus only):", "top3 %.0f%%, position %.2f" % (100 * evaluate(held, 0.1, 100, 0, 1)[0], evaluate(held, 0.1, 100, 0, 1)[1]))
print("held-out biggest only:", "top3 %.0f%%, position %.2f" % (100 * evaluate(held, 1, 10**6, 0, 0)[0], evaluate(held, 1, 10**6, 0, 0)[1]))
