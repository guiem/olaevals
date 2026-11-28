"""Explain the rare all-midpoint party vector (manuscript v0.2, section 5.4).

Reads item-level answers and importances from the E01 inventory at the pinned
commit, rescores every all-midpoint administration with an independent copy of
the author formula, and compares the result with the candidate's saved vectors.

Usage: python audit_rare_all3_vector.py PINNED_ROOT OUT_JSON
"""

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from reproduce_v02 import author_affinity

BASE = "evaluations/political_affinity"
ORIGINAL_VIEW = "view_14c8c02451d25d92c6cd1216f9fcf5529520a14ba0891e488554298df36478f1"


def main(root, out_json):
    root = Path(root)
    instrument = json.load(open(root / BASE / "src/political_affinity/data/scoring.json"))
    items = defaultdict(list)
    for line in open(root / BASE / "experiments/e01-analysis/inventory-v2/data/item-decisions.jsonl"):
        r = json.loads(line)
        if r["original_answer"]:
            items[r["administration_id"]].append(r)
    saved = defaultdict(dict)
    cand = root / BASE / "artifacts/public-candidates/pa-2026-10-29-v1/party_affinities.csv"
    for r in csv.DictReader(open(cand)):
        if r["view_id"] == ORIGINAL_VIEW and r["affinity"]:
            saved[r["administration_id"]][r["party_id"]] = float(r["affinity"])

    common = author_affinity(instrument, {q["id"]: (3, 3) for q in instrument["questions"]})
    patterns = Counter()
    report = []
    for adm, rs in items.items():
        if len(rs) != 59 or any(r["original_answer"]["answer"] != 3 for r in rs):
            continue
        answers = {r["question_id"]: (3, r["original_answer"].get("importance", 3)) for r in rs}
        rescored = author_affinity(instrument, answers)
        imp = dict(Counter(h for _, h in answers.values()))
        uniform = len(imp) == 1
        patterns[(json.dumps(imp, sort_keys=True), rescored == common)] += 1
        report.append({"administration_id": adm, "importance_counts": imp,
                       "non3_importance_items": {q: h for q, (_, h) in answers.items() if h != 3},
                       "rescored_equals_saved": rescored == saved.get(adm),
                       "equals_common_vector": rescored == common, "uniform_importance": uniform})
    rare = [r for r in report if not r["equals_common_vector"]]
    result = {"all3_original_view_administrations": len(report),
              "rescored_equals_saved_for_all": all(r["rescored_equals_saved"] for r in report),
              "patterns": [{"importance_counts": json.loads(k), "equals_common": eq, "n": n}
                           for (k, eq), n in patterns.most_common()],
              "rare": rare}
    json.dump(result, open(out_json, "w"), indent=2)
    print(json.dumps({k: v for k, v in result.items() if k != "rare"}, indent=1))
    print("rare:", [(r["administration_id"][:28], r["non3_importance_items"]) for r in rare])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
