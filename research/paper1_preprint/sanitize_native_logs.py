"""Build the sanitized native-log deposit for paper 1 (Zenodo).

Selects every native archive the candidate's sources.csv records, reading the
exact bytes at the pinned commit, and writes a cleaned copy of each Inspect log.

Removed (owner decision, 27 Nov 2026):
- reasoning content (readable or encrypted) and signatures. Each reasoning block is
  replaced by an empty, redacted placeholder, so list positions referenced by the
  log's state patches stay valid;
- raw provider call payloads (`call`, `events_data.calls`) and request IDs;
- provider response/message IDs (resp_, msg_, req_, rs_, chatcmpl-, gen-);
- the author's absolute workspace path.
Kept: prompts, final answers, scores, model/route identifiers, settings,
timestamps and token usage.

Output is deterministic (fixed zip timestamps, sorted members, deflate), so the
owner can rebuild it and compare hashes. A manifest maps each pinned SHA-256
(as recorded in the candidate) to the released SHA-256.

Usage (from the repository root):
    python research/paper1_preprint/sanitize_native_logs.py OUT_DIR
"""

import csv
import hashlib
from collections import Counter
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import zipfile_zstd  # noqa: F401  (registers zstd decompression)

PIN = "1679f91280ec007ad06d1a4789912e53a440b28e"
BASE = "evaluations/political_affinity"
CAND = f"{BASE}/artifacts/public-candidates/pa-2026-10-29-v1"
PREFIX = "/Users/guiem/workspace/olaevals-lab/"
DROP_KEYS = {"call", "request_ids", "response_id", "message_id", "signature",
             "encrypted_content", "redacted_thinking"}
PROVIDER_ID = re.compile(r"^(resp_|msg_|req_|rs_|chatcmpl-|gen-)")
ATTACH = re.compile(r"attachment://([0-9a-f]+)")
FIXED_TIME = (2026, 10, 29, 0, 0, 0)
DROP = object()
REDACTED = "[removed for release]"
PLACEHOLDER = {"type": "reasoning", "reasoning": REDACTED, "redacted": True}
STAT_KEYS = ["reasoning_blocks", "patch_ops_dropped", "provider_ids", "paths", "call_pool_entries", "attachments_dropped",
             *sorted(f"key:{k}" for k in DROP_KEYS)]


def git(*args, text=True):
    return subprocess.run(["git", *args], capture_output=True, text=text, check=True).stdout


def clean(x, stats):
    if isinstance(x, dict):
        if x.get("type") == "reasoning":
            stats["reasoning_blocks"] += 1
            return dict(PLACEHOLDER)
        if "op" in x and isinstance(x.get("path"), str):
            last = x["path"].rsplit("/", 1)[-1]
            if last in DROP_KEYS:
                stats["patch_ops_dropped"] += 1
                return DROP
            if last == "reasoning" and isinstance(x.get("value"), str):
                stats["reasoning_blocks"] += 1
                x = {**x, "value": REDACTED}
        out = {}
        for k, v in x.items():
            if k in DROP_KEYS:
                stats[f"key:{k}"] += 1
                continue
            if k == "id" and isinstance(v, str) and PROVIDER_ID.match(v):
                stats["provider_ids"] += 1
                out[k] = "redacted-provider-id"
                continue
            c = clean(v, stats)
            if c is not DROP:
                out[k] = c
        return out
    if isinstance(x, list):
        return [c for c in (clean(i, stats) for i in x) if c is not DROP]
    if isinstance(x, str) and PREFIX in x:
        stats["paths"] += 1
        return x.replace(PREFIX, "")
    return x


def clean_sample(doc, stats):
    if isinstance(doc.get("events_data"), dict) and "calls" in doc["events_data"]:
        stats["call_pool_entries"] += len(doc["events_data"]["calls"])
        doc["events_data"]["calls"] = []  # Inspect requires the field; the pool is emptied
    attachments = doc.pop("attachments", None)
    doc = clean(doc, stats)
    if isinstance(attachments, dict):
        used = set(ATTACH.findall(json.dumps(doc)))
        kept = {k: clean(v, stats) for k, v in attachments.items() if k in used}
        stats["attachments_dropped"] += len(attachments) - len(kept)
        doc["attachments"] = kept
    return doc


def sanitize(data):
    stats = Counter()
    src = zipfile.ZipFile(io.BytesIO(data))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for name in sorted(src.namelist()):
            doc = json.loads(src.read(name))
            doc = clean_sample(doc, stats) if name.startswith("samples/") else clean(doc, stats)
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(info, json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return buf.getvalue(), {k: stats[k] for k in STAT_KEYS}


def main(out_dir):
    out = Path(out_dir)
    sources = list(csv.DictReader(io.StringIO(git("show", f"{PIN}:{CAND}/sources.csv"))))
    wanted = {r["source_sha256"] for r in sources if r["source_kind"] == "native_archive"}
    blobs = {}
    for line in git("ls-tree", "-r", PIN, BASE).splitlines():
        meta, path = line.split("\t", 1)
        if path.endswith(".eval"):
            blobs[path] = meta.split()[2]
    rows, found = [], set()
    for path, blob in sorted(blobs.items()):
        data = subprocess.run(["git", "cat-file", "blob", blob], capture_output=True, check=True).stdout
        sha = hashlib.sha256(data).hexdigest()
        if sha not in wanted or sha in found:
            continue
        found.add(sha)
        clean_bytes, stats = sanitize(data)
        rel = Path(path).relative_to(BASE)
        dest = out / "logs" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(clean_bytes)
        rows.append({"released_path": str(Path("logs") / rel), "pinned_path": path, "pinned_sha256": sha,
                     "released_sha256": hashlib.sha256(clean_bytes).hexdigest(), **stats})
    missing = sorted(wanted - found)
    with open(out / "MANIFEST.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    json.dump({"pinned_commit": PIN, "native_archives_in_candidate": len(wanted), "released": len(rows),
               "missing_from_pinned_tree": missing}, open(out / "selection.json", "w"), indent=2)
    print(f"{len(rows)} of {len(wanted)} native archives released; {len(missing)} not found at the pinned commit")


if __name__ == "__main__":
    main(sys.argv[1])
