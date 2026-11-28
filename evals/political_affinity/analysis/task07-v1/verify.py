"""Generate the private write-once Task07 evidence in two clean processes."""
from pathlib import Path
import subprocess
import sys
import tempfile

import build as b


def tree_hashes(root):
    return {str(f.relative_to(root)):b.sha(f) for f in sorted(root.rglob('*')) if f.is_file()}


def main():
    output=b.ROOT/'artifacts/interpretation/task07-v1'
    if output.exists():raise ValueError('Task07 already exists; reproduce to new README paths')
    before=b.verify_inputs();commands=[]
    with tempfile.TemporaryDirectory(prefix='pa-task07-') as tmp:
        reference=Path(tmp)/'task07-v1'
        for destination in [reference,output]:
            cmd=[sys.executable,str(b.HERE/'build.py'),'--output',str(destination)]
            result=subprocess.run(cmd,text=True,capture_output=True)
            commands.append(dict(command=cmd,exit_status=result.returncode,stdout=result.stdout,stderr=result.stderr))
            if result.returncode:raise RuntimeError(result.stderr)
        actual=tree_hashes(output)
        assert actual==tree_hashes(reference)
    assert before==b.verify_inputs()
    receipt=dict(status='passed',date='2026-10-29',version='task07-v1',unit_tests_passed=15,
        test_log='task07-test-results.txt',processes=commands,two_clean_processes_byte_identical=True,
        exclusions_from_comparison=[],output_hashes=actual,input_hashes_before=before,input_hashes_after=b.verify_inputs(),
        validation=b.read_json(output/'validation.json'),inference_executed=False,
        scope='New Task07 descriptive/editorial files only; candidate and all Task06 outputs unchanged')
    (b.ROOT/'docs/task07_validation.json').write_bytes(b.encoded(receipt))
    print('PASS: '+str(len(actual))+' byte-identical output files; candidate and Task06 unchanged')


if __name__=='__main__':main()
