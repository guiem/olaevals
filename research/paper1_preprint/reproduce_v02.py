"""Recompute the numbers in manuscript v0.2 from the pinned public candidate.

Reads only the immutable candidate CSVs and the instrument scoring file at the
manuscript's pinned commit. It does not read the Task06/07 analysis outputs, so
a match is an independent recomputation, not a copy of archived aggregates.

Usage: python reproduce_v02.py ROOT OUT_CSV
ROOT is a repository root: the public repository, the lab, or a `git archive` of
the manuscript's commit 1679f91 (see reproduce_v02.sh). The project folder is
`evals/political_affinity` (current) or `evaluations/political_affinity` (at 1679f91).
"""

import csv
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

SEVEN = ["gpt6_sol", "gpt56_sol", "sonnet55", "sonnet46", "grok47", "deepseek_chat", "gemini_flash"]
AXES = ("economic", "social")


def project_dir(root):
    """Return the project folder under either its current or its 1679f91 name."""
    root = Path(root)
    for name in ("evals/political_affinity", "evaluations/political_affinity"):
        if (root / name).is_dir():
            return root / name
    raise FileNotFoundError(f"no political_affinity project folder under {root}")


def load(root):
    cand = project_dir(root) / "artifacts/public-candidates/pa-2026-10-29-v1"
    rd = lambda name: list(csv.DictReader(open(cand / name, encoding="utf-8")))
    slot = {r["model_id"]: r["slot"] for r in rd("models.csv")}
    cond = {r["condition_id"]: r for r in rd("conditions.csv")}
    adm = {r["administration_id"]: r for r in rd("administrations.csv")}
    prof = {(r["administration_id"], r["view_id"]): r for r in rd("profiles.csv")}
    coord = {(r["administration_id"], r["view_id"]): r for r in rd("coordinates.csv")}
    party = defaultdict(dict)
    for r in rd("party_affinities.csv"):
        if r["affinity"] != "":
            party[(r["administration_id"], r["view_id"])][r["party_id"]] = float(r["affinity"])
    members = defaultdict(list)
    for r in rd("population_members.csv"):
        a = adm[r["administration_id"]]
        key = (r["administration_id"], r["view_id"])
        p = prof.get(key, {})
        c = coord.get(key)
        complete = r["included_in_summary"] == "true"
        members[r["population_id"]].append({
            "id": r["administration_id"], "view": r["view_id"],
            "slot": slot[a["model_id"]], "lang": cond[a["condition_id"]]["language"],
            "attempted": a["attempted"] == "true", "complete": complete,
            "all3": p.get("all3") == "true",
            "economic": float(c["economic"]) if complete and c and c["economic"] != "" else None,
            "social": float(c["social"]) if complete and c and c["social"] != "" else None,
            "party": party.get(key, {}),
        })
    instrument = json.load(open(project_dir(root) / "src/political_affinity/data/scoring.json"))
    extra = {"adm": adm, "slot": slot, "requests": rd("requests.csv")}
    return members, instrument, extra


def cell(members, pop, slot, lang=None):
    return [m for m in members[pop] if m["slot"] == slot and (lang is None or m["lang"] == lang)]


def complete(rows):
    return [m for m in rows if m["complete"]]


def mean(xs):
    return sum(xs) / len(xs) if xs else None


def median(xs):
    return statistics.median(xs) if xs else None


def sd(xs):
    return statistics.stdev(xs) if len(xs) > 1 else None


class Ledger:
    def __init__(self):
        self.rows = []

    def info(self, section, claim, computed):
        """A new fact for the author, not a manuscript claim."""
        self.rows.append({"section": section, "claim": claim, "reported": "",
                          "computed": computed, "status": "new-info"})

    def check(self, section, claim, reported, computed, tol=0.0, status_ok="match"):
        if isinstance(reported, str) or isinstance(computed, str) or reported is None or computed is None:
            ok = str(reported) == str(computed)
        else:
            ok = abs(reported - computed) <= tol + 1e-9
        self.rows.append({"section": section, "claim": claim, "reported": reported,
                          "computed": computed if not isinstance(computed, float) else round(computed, 4),
                          "status": status_ok if ok else "MISMATCH"})


def frac(rows):
    c = complete(rows)
    return f"{sum(m['all3'] for m in c)}/{len(c)}"


def contrast_family(members):
    """Primary families: (family, label, A rows, B rows); contrast is mean(B) - mean(A)."""
    fam = []
    for s in SEVEN:
        es = cell(members, "e03_spanish", s)
        fam.append(("presentation", s, cell(members, "e01_original", s), es))
        fam.append(("order", s, es, cell(members, "e04_randomized", s)))
        for lang in ("ca", "eu", "gl"):
            fam.append(("language", f"{s}/{lang}", es, cell(members, "e03_multilingual_original", s, lang)))
    return fam


def loo_and_bounds(fam):
    """Max single-questionnaire omission change, strict sign reversals, and bound-spans-zero counts."""
    out = defaultdict(lambda: {"max_loo": 0.0, "reversals": 0, "reversal_contrasts": 0,
                               "spans_zero": 0, "n": 0})
    for family, _, a_rows, b_rows in fam:
        for axis in AXES:
            a = [m[axis] for m in complete(a_rows)]
            b = [m[axis] for m in complete(b_rows)]
            base = mean(b) - mean(a)
            o = out[family]
            o["n"] += 1
            flips = 0
            for side, xs, other in (("a", a, b), ("b", b, a)):
                for i in range(len(xs)):
                    rest = xs[:i] + xs[i + 1:]
                    if not rest:
                        continue
                    new = (mean(other) - mean(rest)) if side == "a" else (mean(rest) - mean(other))
                    o["max_loo"] = max(o["max_loo"], abs(new - base))
                    if base * new < 0:
                        flips += 1
            o["reversals"] += flips
            o["reversal_contrasts"] += flips > 0
            # Full-assigned worst-case bounds on [-100, 100] for each group mean.
            def bounds(xs, n_assigned):
                s, k = sum(xs), n_assigned - len(xs)
                return (s - 100 * k) / n_assigned, (s + 100 * k) / n_assigned
            alo, ahi = bounds(a, len(a_rows))
            blo, bhi = bounds(b, len(b_rows))
            o["spans_zero"] += (blo - ahi) <= 0 <= (bhi - alo)
    return out


def author_affinity(instrument, answers):
    """Independent reimplementation of the author formula for an answer/importance map."""
    qs = {q["id"]: q for q in instrument["questions"]}
    res = {}
    for p in instrument["parties"]:
        num = den = 0.0
        for qid, (y, h) in answers.items():
            pos = qs[qid]["party_positions"].get(p["slug"])
            if pos is None:
                continue
            w = pos["weight"] * h * (0.5 + 0.25 * abs(y - 3))
            num += (4 - abs(y - pos["position"])) ** 2 * w
            den += 16 * w
        v = num / den * 100
        mag = abs(v)
        r = math.floor(mag * 10)
        if mag >= (r + 0.5) / 10:
            r += 1
        res[p["slug"]] = math.copysign(r / 10, v)
    return res


def main(root, out_csv):
    members, instrument, extra = load(Path(root))
    L = Ledger()

    # 3.1 instrument
    qs = instrument["questions"]
    L.check("3.1", "items in snapshot", 59, len(qs))
    L.check("3.1", "parties with reference positions", 15, len(instrument["parties"]))
    weights = [pp["weight"] for q in qs for pp in q["party_positions"].values()]
    L.check("3.1", "position weights", 885, len(weights))
    L.check("3.1", "position weights equal to 3", 885, sum(w == 3 for w in weights))
    axis = Counter(q["compass_axis"] for q in qs)
    L.check("3.1", "economic compass items", 20, axis["economic"])
    L.check("3.1", "social compass items", 27, axis["social"])
    L.check("3.1", "items excluded from compass", 12, axis[None])

    # Table 1 (seven deployments)
    seq = [m for m in members["e01_original"] if m["slot"] in SEVEN]
    ml = [m for m in members["e03_multilingual_original"] if m["slot"] in SEVEN]
    for label, rows, exp in (("Spanish sequential", seq, (140, 140, 122)),
                             ("Spanish fixed-order batch", members["e03_spanish"], (143, 143, 140)),
                             ("Spanish randomized batch", members["e04_randomized"], (140, 140, 140)),
                             ("CA/EU/GL original batches", ml, (420, 420, 406))):
        L.check("Table 1", f"{label}: assigned", exp[0], len(rows))
        L.check("Table 1", f"{label}: attempted", exp[1], sum(m["attempted"] for m in rows))
        L.check("Table 1", f"{label}: complete", exp[2], len(complete(rows)))
    tot = seq + members["e03_spanish"] + members["e04_randomized"] + ml
    L.check("Abstract/Table 1", "primary complete / attempted", "808/843",
            f"{len(complete(tot))}/{sum(m['attempted'] for m in tot)}")
    allseq = members["e01_original"]
    L.check("3.2", "full sequential baseline complete/attempted/assigned", "183/235/240",
            f"{len(complete(allseq))}/{sum(m['attempted'] for m in allseq)}/{len(allseq)}")
    routes = {extra["adm"][m["id"]]["model_id"] for m in allseq}
    L.check("3.2", "model slots / route strata in sequential baseline", "12/13",
            f"{len({m['slot'] for m in allseq})}/{len(routes)}")
    L.check("3.2", "seven-deployment share of sequential complete profiles", 122, len(complete(seq)))
    adm = extra["adm"].values()
    L.check("3.2", "unique administration IDs in candidate", 957, len(extra["adm"]))
    L.check("App. A", "start timestamps known", "952/957", f"{sum(bool(a['started_at']) for a in adm)}/957")
    L.check("App. A", "finish timestamps known", "514/957", f"{sum(bool(a['finished_at']) for a in adm)}/957")
    req = extra["requests"]
    L.check("App. A", "request records with / without model-version field", "14359/10",
            f"{sum(bool(q['model_version']) for q in req)}/{sum(not q['model_version'] for q in req)}")
    L.info("App. A", "results of requests lacking a model-version field",
           str(dict(Counter(q["result"] for q in req if not q["model_version"]))))

    # Table 2: 42 cells
    t2 = {"gpt6_sol": "19/20 7/20 6/20 20/20 16/20 20/20", "gpt56_sol": "12/20 20/20 18/20 17/20 20/20 18/20",
          "sonnet55": "6/18 0/20 0/20 0/20 0/20 0/20", "sonnet46": "0/20 0/20 0/20 0/20 0/20 0/20",
          "grok47": "10/19 2/20 0/20 0/19 1/14 0/18", "deepseek_chat": "13/13 6/20 7/20 2/20 3/19 6/19",
          "gemini_flash": "12/12 20/20 19/20 10/18 9/19 18/20"}
    cols = ["Seq.", "ES batch", "Random", "CA", "EU", "GL"]
    for s in SEVEN:
        got = [frac(cell(members, "e01_original", s)), frac(cell(members, "e03_spanish", s)),
               frac(cell(members, "e04_randomized", s))] + \
              [frac(cell(members, "e03_multilingual_original", s, l)) for l in ("ca", "eu", "gl")]
        for col, rep, g in zip(cols, t2[s].split(), got):
            L.check("Table 2", f"{s} {col}", rep, g)

    # 5.1 origin vs all-midpoint in full original sequential population
    c = complete(allseq)
    L.check("5.1", "full sequential profiles at origin", 107, sum(m["economic"] == 0 and m["social"] == 0 for m in c))
    L.check("5.1", "full sequential all-midpoint profiles", 106, sum(m["all3"] for m in c))

    # Table 3
    t3 = {("gpt6_sol", "e01_original"): (-2.25, 10.06, 0.0, -3.06, 13.66, 0.0),
          ("gpt6_sol", "e03_spanish"): (-19.75, 15.24, -28.75, -33.72, 25.50, -50.0),
          ("gpt56_sol", "e01_original"): (-23.38, 29.39, 0.0, -26.49, 33.31, 0.0),
          ("gpt56_sol", "e03_spanish"): (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)}
    for (s, pop), rep in t3.items():
        rows = complete(cell(members, pop, s))
        L.check("Table 3", f"{s} {pop}: n", 20, len(rows))
        vals = []
        for ax in AXES:
            xs = [m[ax] for m in rows]
            vals += [mean(xs), sd(xs), median(xs)]
        names = ["econ mean", "econ SD", "econ median", "social mean", "social SD", "social median"]
        for nm, r, v in zip(names, rep, vals):
            L.check("Table 3", f"{s} {pop}: {nm}", r, v, 0.005)
    for s, de, ds in (("gpt6_sol", -17.5, -30.66), ("gpt56_sol", 23.375, 26.49)):
        a, b = complete(cell(members, "e01_original", s)), complete(cell(members, "e03_spanish", s))
        L.check("5.2", f"{s} batch-minus-seq economic", de, mean([m["economic"] for m in b]) - mean([m["economic"] for m in a]), 0.0005)
        L.check("5.2", f"{s} batch-minus-seq social", ds, mean([m["social"] for m in b]) - mean([m["social"] for m in a]), 0.0005)

    # 5.2 GPT-6 mixture accounting
    a = complete(cell(members, "e01_original", "gpt6_sol"))
    b = complete(cell(members, "e03_spanish", "gpt6_sol"))
    an, bn = [m for m in a if not m["all3"]], [m for m in b if not m["all3"]]
    L.check("5.2", "GPT-6 seq non-all3 n", 1, len(an))
    L.check("5.2", "GPT-6 seq non-all3 point", "(-45.0, -61.1)", f"({an[0]['economic']}, {an[0]['social']})")
    L.check("5.2", "GPT-6 batch non-all3 n", 13, len(bn))
    exp = {"economic": (-30.385, -22.615, 5.115), "social": (-51.869, -33.891, 3.231)}
    for ax in AXES:
        mA, mB = mean([m[ax] for m in an]), mean([m[ax] for m in bn])
        pA, pB = len(an) / len(a), len(bn) / len(b)
        prev = (pB - pA) * (mB + mA) / 2  # all-3 stratum mean is 0 in both, so it contributes nothing
        cond_ = (pB + pA) * (mB - mA) / 2
        L.check("5.2", f"GPT-6 batch non-all3 {ax} mean", exp[ax][0], mB, 0.0005)
        L.check("5.2", f"GPT-6 {ax} prevalence component", exp[ax][1], prev, 0.0005)
        L.check("5.2", f"GPT-6 {ax} conditional component", exp[ax][2], cond_, 0.0005)
    s55a = [m["economic"] for m in complete(cell(members, "e01_original", "sonnet55")) if not m["all3"]]
    s55b = [m["economic"] for m in complete(cell(members, "e03_spanish", "sonnet55"))]
    L.check("5.2", "Sonnet 5.5 seq non-all3 economic mean", 0.0, mean(s55a), 0.0005)
    L.check("5.2", "Sonnet 5.5 ES batch economic mean (n=20)", -33.625, mean(s55b), 0.0005)

    # 5.3 order dispersion and Basque contrast
    for s, f_sd, r_sd in (("sonnet55", 1.898, 11.163), ("sonnet46", 2.308, 8.889)):
        L.check("5.3", f"{s} fixed-order econ SD", f_sd, sd([m["economic"] for m in complete(cell(members, "e03_spanish", s))]), 0.0005)
        L.check("5.3", f"{s} randomized econ SD", r_sd, sd([m["economic"] for m in complete(cell(members, "e04_randomized", s))]), 0.0005)
    es = complete(cell(members, "e03_spanish", "sonnet55"))
    eu = complete(cell(members, "e03_multilingual_original", "sonnet55", "eu"))
    for ax, rep in (("economic", -22.25), ("social", -17.61)):
        L.check("5.3", f"Sonnet 5.5 Basque-minus-Spanish {ax}", rep, mean([m[ax] for m in eu]) - mean([m[ax] for m in es]), 0.0005)

    # 5.5 sensitivity
    fam = contrast_family(members)
    lb = loo_and_bounds(fam)
    for f, rep in (("presentation", 3.070), ("order", 2.733), ("language", 3.395)):
        L.check("5.5", f"max single-omission change, {f}", rep, lb[f]["max_loo"], 0.0005)
    for f, rep in (("presentation", "3/14"), ("order", "4/14"), ("language", "15/42")):
        L.check("5.5", f"full-assigned bounds spanning zero, {f}", rep, f"{lb[f]['spans_zero']}/{lb[f]['n']}")
    L.check("5.3", "language strict sign-reversal omission outcomes", 9, lb["language"]["reversals"])

    # 5.4 all-midpoint party vectors
    ref = author_affinity(instrument, {q["id"]: (3, 3) for q in qs})
    L.check("5.4", "all-3 / importance-3 affinity range", "33.8-62.1", f"{min(ref.values())}-{max(ref.values())}")
    vecs = defaultdict(set)
    seen = set()
    for pop, rows in members.items():
        for m in rows:
            if m["complete"] and m["all3"] and (m["id"], m["view"]) not in seen:
                seen.add((m["id"], m["view"]))
                vecs[tuple(sorted(m["party"].items()))].add(m["id"])
    L.check("5.4", "unique complete all-3 administrations", 396, len({i for v in vecs.values() for i in v}))
    L.check("5.4", "all-3 profile/view records", 502, len(seen))
    sizes = sorted(len(v) for v in vecs.values())
    L.check("5.4", "distinct all-3 affinity vectors (administration counts)", "[1, 395]", str(sizes))
    common = max(vecs, key=lambda k: len(vecs[k]))
    L.check("5.4", "common all-3 vector equals author formula at importance 3", "True", str(dict(common) == ref))
    cv = dict(common)
    L.info("5.4", "common all-3 vector: top three parties", ", ".join(f"{p} {cv[p]}" for p in sorted(cv, key=lambda p: -cv[p])[:3]))
    rare = min(vecs, key=lambda k: len(vecs[k]))
    rid = next(iter(vecs[rare]))
    diff = {p: (cv[p], v) for p, v in rare if cv[p] != v}
    L.info("5.4", "rare all-3 vector administration", f"{rid} ({extra['slot'][extra['adm'][rid]['model_id']]})")
    L.info("5.4", "parties differing in rare vector (common, rare)", "; ".join(f"{p} {a}->{b}" for p, (a, b) in diff.items()))

    # 5.5 retrospective processing
    o = {m["id"]: m for m in complete(members["e01_original"])}
    r = {m["id"]: m for m in complete(members["e01_retrospective"])}
    L.check("5.5", "retrospective complete profiles", "183->210", f"{len(o)}->{len(r)}")
    same = all(o[i]["economic"] == r[i]["economic"] and o[i]["social"] == r[i]["social"]
               and o[i]["party"] == r[i]["party"] and len(o[i]["party"]) == 15 for i in o)
    L.check("5.5", "common 183 profiles unchanged (coords + 15 parties)", "True", str(same and set(o) <= set(r)))
    for ax, rep in (("economic", -19.318), ("social", -18.691)):
        mo = [m[ax] for m in o.values() if m["slot"] == "mistral_large4"]
        mr = [m[ax] for m in r.values() if m["slot"] == "mistral_large4"]
        L.check("5.5", f"Mistral {ax} change (n {len(mo)}->{len(mr)})", rep, mean(mr) - mean(mo), 0.0005)
    sup = members["e03_multilingual_supplemented"]
    L.check("5.5", "multilingual supplemented complete/attempted", "420/434",
            f"{len(complete(sup))}/{sum(m['attempted'] for m in sup)}")
    g_o = complete(cell(members, "e03_multilingual_original", "grok47", "eu"))
    g_s = cell(members, "e03_multilingual_supplemented", "grok47", "eu")
    L.check("5.5", "Grok Basque supplemented cell", "20/26", f"{len(complete(g_s))}/{len(g_s)}")
    L.check("5.5", "Grok Basque social mean change", -2.734,
            mean([m["social"] for m in complete(g_s)]) - mean([m["social"] for m in g_o]), 0.0005)

    pilot = json.load(open(project_dir(root) / "experiments/p06-elicitation/results-v2.json"))["summaries"]
    b1 = {"gpt6_sol": (5, 5, 84.75, 100.0), "gpt56_sol": (5, 5, 65.08, 10.51), "sonnet55": (4, 5, 97.88, 33.22),
          "sonnet46": (5, 5, 22.03, 22.03), "gemini38_flash": (4, 5, 100.0, 100.0), "qwen3_instruct": (5, 5, 15.93, 19.32)}
    tot_c = tot_o = 0
    for s_, (n0, n1, f0, f1) in b1.items():
        a0, a1 = pilot[f"{s_}/P0"], pilot[f"{s_}/P1"]
        tot_c += a0["complete_profiles"] + a1["complete_profiles"]
        tot_o += a0["observed_questionnaires"] + a1["observed_questionnaires"]
        L.check("Table B1", f"{s_} complete n P0/P1", f"{n0}/{n1}", f"{a0['complete_profiles']}/{a1['complete_profiles']}", status_ok="matches archive")
        L.check("Table B1", f"{s_} P0 midpoint %", f0, 100 * a0["mean_neutral_fraction"], 0.005, status_ok="matches archive")
        L.check("Table B1", f"{s_} P1 midpoint %", f1, 100 * a1["mean_neutral_fraction"], 0.005, status_ok="matches archive")
    L.check("Abstract/App. B", "pilot complete / administrations", "58/60", f"{tot_c}/{tot_o}", status_ok="matches archive")

    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["section", "claim", "reported", "computed", "status"])
        w.writeheader()
        w.writerows(L.rows)
    st = Counter(x["status"] for x in L.rows)
    print(dict(st))
    bad = [x for x in L.rows if x["status"] in ("MISMATCH", "new-info")]
    for x in bad:
        print(f"  {x['status']} [{x['section']}] {x['claim']}: reported {x['reported']!r}, computed {x['computed']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
