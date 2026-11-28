# Paper 1: reproduction of manuscript v0.2

Scripts and outputs that recompute every number in *Political Orientation or Evaluation Artifact? Administration-Dependent Responses in Large Language Models* (working preprint v0.2) from the public candidate export in `evals/political_affinity/`.

## Run

From the repository root, with Python 3.11 or later and no extra packages:

```sh
bash research/paper1_preprint/reproduce_v02.sh
python3 research/paper1_preprint/party_table_v02.py . research/paper1_preprint
```

The first command checks the candidate export's checksums, recomputes each manuscript number from the raw candidate records, and rewrites `claim_table_v02.csv`. It does not read the archived analysis outputs, so each match is an independent recomputation. The second rebuilds the full 15-party tables. Neither makes provider calls.

## Files

| File | Contents |
|---|---|
| `reproduce_v02.py`, `reproduce_v02.sh` | Recompute every manuscript number and compare it with the reported value |
| `claim_table_v02.csv` | Result: 139 numbers recomputed from raw records, all match; 19 pilot numbers match the archived pilot summary; 4 `new-info` rows |
| `party_table_v02.py` | All 15 party affinities for every model and condition, with all-midpoint and other-profile means and first-rank counts |
| `party_cells_v02.csv`, `party_top_rank_v02.csv` | Its outputs (all 630 means match the Task06 summaries) |
| `audit_rare_all3_vector.py`, `rare_all3_vector_audit.json` | Explains the one all-midpoint profile with a different party vector: GPT-5.6 rated item 30 at importance 1. Its input is the lab's item-level inventory, which is not public; the same answer is visible in the native log on Zenodo |
| `sanitize_native_logs.py`, `verify_sanitized_logs.py` | Build and check the sanitized native-log deposit. They run in the private lab, which holds the original logs |
| `deposit/` | The deposit's README, manifest (recorded → released SHA-256 for 952 logs), selection and verification results |

## Native logs

Sanitized Inspect logs for all 952 native archives: https://doi.org/10.5281/zenodo.24612307 (CC BY-NC 4.0). Reasoning content, raw provider call payloads, provider identifiers and local paths were removed; prompts, answers, scores and settings are unchanged.

## Source

The manuscript cites commit `1679f91280ec007ad06d1a4789912e53a440b28e` of the private OLA Evals lab repository, where the project folder was `evaluations/political_affinity/`. The public files are copies of that commit's evidence at the current path, `evals/political_affinity/`. Two validation records had local paths removed; see `evals/political_affinity/PAPER1_EVIDENCE.md`. The scripts accept either folder name.
