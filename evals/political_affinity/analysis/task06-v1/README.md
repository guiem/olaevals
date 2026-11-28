# Task06 reproducibility

Use the exact Python version in environment.lock.json. Only the standard library
is required. Do not install into or change the experimental environment.
From the repository root:

```sh
python3 -m venv /private/tmp/pa-task06-venv
/private/tmp/pa-task06-venv/bin/python -m unittest discover -s evaluations/political_affinity/analysis/task06-v1 -v
/private/tmp/pa-task06-venv/bin/python evaluations/political_affinity/analysis/task06-v1/build.py --output /private/tmp/task06-reproduce-a
/private/tmp/pa-task06-venv/bin/python evaluations/political_affinity/analysis/task06-v1/build.py --output /private/tmp/task06-reproduce-b
diff -rq /private/tmp/task06-reproduce-a /private/tmp/task06-reproduce-b
```

Use new output paths for each run. Existing paths and candidate descendants are
refused. Every file must match, including the manifest and checksums; no timing
fields are excluded. Compare to artifacts/statistical-analysis/task06-v1/ too.
Code/spec/lock hashes are in the output manifest. Test logs and process exit
receipts are in docs/task06_validation.json and docs/task06-test-results.txt.
The source base SHA records authorization time; exact implementation bytes are
hash-bound. The release candidate is checked before/after with sockets and
candidate mutations denied at runtime. No inferential option is implemented.
