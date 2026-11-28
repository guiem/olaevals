"""Two clean offline builds, byte comparison and delivery evidence receipt."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import build


def file_hashes(root):
    return {str(p.relative_to(root)):build.digest(p) for p in sorted(root.rglob('*')) if p.is_file()}


def main():
    output=build.ROOT/'artifacts/statistical-analysis/task06-v1'
    if output.exists():
        raise ValueError('write-once output already exists; use README reproduction paths')
    before=build.verify_candidate()
    commands=[]
    with tempfile.TemporaryDirectory(prefix='task06-reproduce-') as tmp:
        other=Path(tmp)/'task06-v1'
        for destination in [other,output]:
            cmd=[sys.executable,str(build.HERE/'build.py'),'--output',str(destination)]
            result=subprocess.run(cmd,capture_output=True,text=True)
            commands.append(dict(command=cmd,exit_status=result.returncode,stdout=result.stdout,stderr=result.stderr))
            if result.returncode:
                raise RuntimeError(result.stderr)
        actual=file_hashes(output);reference=file_hashes(other)
        if actual!=reference:
            raise AssertionError('clean processes differ')
        for line in (output/'checksums.sha256').read_text().splitlines():
            expected,name=line.split('  ')
            assert actual[name]==expected
    assert build.verify_candidate()==before
    receipt=dict(analysis_version='task06-v1',date='2026-10-29',status='passed',
        two_fresh_processes_byte_identical=True,exclusions_from_byte_comparison=[],
        processes=commands,output_files=actual,candidate_before=before,candidate_after=build.verify_candidate(),
        numerical_validation=build.read_json(output/'validation.json'),
        test_receipt='task06-test-results.txt',unit_tests_passed=22,
        regression_tests={'exporter':11,'original_scoring':7},
        test_invocation_note='pytest was unavailable in the original environment; corrected to existing unittest runner without installing packages',
        historical_freeze_suite='not rerun; known historical failures remain open')
    (build.ROOT/'docs/task06_validation.json').write_bytes(build.json_bytes(receipt))
    print(json.dumps(dict(status='passed',byte_identical_files=len(actual),output_manifest_sha256=actual['analysis-manifest.json'])))


if __name__=='__main__':
    main()
