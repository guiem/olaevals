"""Full 15-party affinity reporting for manuscript v0.2 (Priority 0, item 3).

Covers the complete primary family: 7 deployments x 6 conditions x 15 parties.
For each cell and party it reports completion counts, mean, median, sample SD,
the all-midpoint and other-profile stratum means, and how often the party is
ranked first (ties counted separately). Means are cross-checked against the
archived Task06 party summaries.

Usage: python party_table_v02.py ROOT OUT_DIR   (ROOT as in reproduce_v02.py)
"""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

from reproduce_v02 import SEVEN, author_affinity, cell, complete, load, mean, median, project_dir, sd

CONDITIONS = [("seq", "e01_original", None), ("es_batch", "e03_spanish", None),
              ("random", "e04_randomized", None), ("ca", "e03_multilingual_original", "ca"),
              ("eu", "e03_multilingual_original", "eu"), ("gl", "e03_multilingual_original", "gl")]
TASK06_POP = {"e01_original": "e01_original", "e03_spanish": "e03_spanish",
              "e04_randomized": "e04_randomized", "e03_multilingual_original": "e03_multilingual_original"}


def r3(x):
    return None if x is None else round(x, 3)


def top_parties(vec):
    best = max(vec.values())
    return [p for p, v in vec.items() if v == best]


def main(root, out_dir):
    root, out = Path(root), Path(out_dir)
    members, instrument, _ = load(root)
    cand = project_dir(root) / "artifacts/public-candidates/pa-2026-10-29-v1"
    names = {r["party_id"]: r["name"] for r in csv.DictReader(open(cand / "parties.csv"))}
    order = [p["slug"] for p in instrument["parties"]]
    ref = author_affinity(instrument, {q["id"]: (3, 3) for q in instrument["questions"]})

    rows, tops = [], []
    for s in SEVEN:
        for label, pop, lang in CONDITIONS:
            allrows = cell(members, pop, s, lang)
            comp = complete(allrows)
            other = [m for m in comp if not m["all3"]]
            first = Counter()
            ties = 0
            for m in comp:
                t = top_parties(m["party"])
                ties += len(t) > 1
                for p in t:
                    first[p] += 1
            first_other = Counter(p for m in other for p in top_parties(m["party"]))
            tops.append({"slot": s, "condition": label, "n_complete": len(comp), "n_all3": len(comp) - len(other),
                         "profiles_with_tied_top": ties,
                         "top_party_all": json.dumps(dict(first.most_common()), ensure_ascii=False),
                         "top_party_other_profiles": json.dumps(dict(first_other.most_common()), ensure_ascii=False)})
            for p in order:
                xs = [m["party"][p] for m in comp]
                xo = [m["party"][p] for m in other]
                rows.append({"slot": s, "condition": label, "party_id": p, "party": names[p],
                             "n_assigned": len(allrows), "n_attempted": sum(m["attempted"] for m in allrows),
                             "n_complete": len(comp), "n_all3": len(comp) - len(other),
                             "mean": r3(mean(xs)), "median": r3(median(xs)), "sd": r3(sd(xs)),
                             "min": min(xs) if xs else None, "max": max(xs) if xs else None,
                             "all3_reference": ref[p], "mean_other_profiles": r3(mean(xo)),
                             "n_other_profiles": len(xo), "ranked_first": first[p]})

    # Cross-check means against archived Task06 summaries for the same populations.
    t06 = {}
    for r in csv.DictReader(open(project_dir(root) / "artifacts/statistical-analysis/task06-v1/party-summaries.csv")):
        if r["population_id"] in TASK06_POP.values() and r["mean"]:
            t06[(r["population_id"], r["slot"], r["language"], r["metric"])] = float(r["mean"])
    checked = diff = 0
    for row in rows:
        pop, lang = next((p, l) for lab, p, l in CONDITIONS if lab == row["condition"])
        key = (pop, row["slot"], lang or "es", row["party_id"])
        if key in t06 and row["mean"] is not None:
            checked += 1
            diff += abs(t06[key] - row["mean"]) > 0.0005

    out.mkdir(parents=True, exist_ok=True)
    for name, data in (("party_cells_v02.csv", rows), ("party_top_rank_v02.csv", tops)):
        with open(out / name, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=list(data[0]))
            w.writeheader()
            w.writerows(data)
    print(f"{len(rows)} party cells, {len(tops)} model-condition cells; "
          f"Task06 cross-check: {checked} means compared, {diff} differ")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
