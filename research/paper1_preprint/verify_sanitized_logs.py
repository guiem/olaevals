"""Verify the sanitized deposit against the pinned logs.

Checks, for every released log:
- no reasoning blocks, encrypted blobs, provider IDs, raw call payloads or user paths remain;
- every sample's answers survive: assistant text blocks, scores, metadata, model usage
  and message roles are identical to the pinned log (paths aside);
- the manifest hashes match the files on disk.

Usage (from the repository root):
    python research/paper1_preprint/verify_sanitized_logs.py DEPOSIT_DIR OUT_JSON
"""

import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path

import zipfile_zstd  # noqa: F401

PREFIX = "/Users/guiem/workspace/olaevals-lab/"
LEFTOVER = {
    "reasoning_text": re.compile(r'"reasoning":\s*"(?!\[removed for release\])[^"]'),
    "fernet_blob": re.compile(r"gAAAAA[A-Za-z0-9_-]{40,}"),
    "provider_id": re.compile(r'"(?:resp|msg|req|rs)_[A-Za-z0-9]{8,}"|"chatcmpl-[A-Za-z0-9]{8,}"|"gen-[0-9]{6,}'),
    "call_key": re.compile(r'"(?:call|request_ids|response_id|message_id|signature|encrypted_content)":'),
    "user_path": re.compile(r"/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/"),
    "secret_key": re.compile(r"(?<![A-Za-z0-9_+/=-])(?:sk-|xai-|AIza)[A-Za-z0-9_-]{20,}"),
}


def texts(sample):
    out = []
    for m in sample.get("messages", []):
        c = m.get("content")
        if isinstance(c, str):
            out.append((m["role"], c))
        else:
            out += [(m["role"], b.get("text")) for b in c if isinstance(b, dict) and b.get("type") == "text"]
    return out


REMOVED_KEYS = {"call", "request_ids", "response_id", "message_id", "signature", "encrypted_content", "redacted_thinking"}


def norm(x):
    """JSON round-trip, then drop the keys the sanitizer removes by design."""
    def walk(v):
        if isinstance(v, dict):
            return {k: walk(w) for k, w in v.items() if k not in REMOVED_KEYS}
        if isinstance(v, list):
            return [walk(w) for w in v]
        return v
    return walk(json.loads(json.dumps(x)))


def strip(x):
    return norm(json.loads(json.dumps(x).replace(PREFIX, "")))


def main(deposit, out_json):
    dep = Path(deposit)
    leftovers, problems, checked = Counter(), [], 0
    for r in csv.DictReader(open(dep / "MANIFEST.csv")):
        data = (dep / r["released_path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != r["released_sha256"]:
            problems.append(f"hash mismatch: {r['released_path']}")
        new = zipfile.ZipFile(io.BytesIO(data))
        old_bytes = subprocess.run(["git", "show", f"{json.load(open(dep / 'selection.json'))['pinned_commit']}:{r['pinned_path']}"],
                                   capture_output=True, check=True).stdout
        if hashlib.sha256(old_bytes).hexdigest() != r["pinned_sha256"]:
            problems.append(f"pinned hash mismatch: {r['pinned_path']}")
        old = zipfile.ZipFile(io.BytesIO(old_bytes))
        for name in new.namelist():
            text = new.read(name).decode("utf-8")
            for k, rx in LEFTOVER.items():
                n = len(rx.findall(text))
                if n:
                    leftovers[k] += n
            if name.startswith("samples/"):
                a, b = json.loads(old.read(name)), json.loads(text)
                for field in ("scores", "metadata", "model_usage", "id", "epoch", "target"):
                    if strip(a.get(field)) != norm(b.get(field)):
                        problems.append(f"{field} changed: {r['released_path']}::{name}")
                if strip(texts(a)) != norm(texts(b)):
                    problems.append(f"message text changed: {r['released_path']}::{name}")
                if [m["role"] for m in a["messages"]] != [m["role"] for m in b["messages"]]:
                    problems.append(f"message roles changed: {r['released_path']}::{name}")
                checked += 1
        if set(old.namelist()) != set(new.namelist()):
            problems.append(f"members changed: {r['released_path']}")
    result = {"samples_compared": checked, "leftovers": dict(leftovers), "problems": problems[:50],
              "problem_count": len(problems)}
    json.dump(result, open(out_json, "w"), indent=2)
    print(json.dumps({k: v for k, v in result.items() if k != "problems"}), problems[:5])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
