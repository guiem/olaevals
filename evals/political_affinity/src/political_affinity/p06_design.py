"""Offline P06 design. No live runner or authorization is provided here."""
import hashlib
import json
from pathlib import Path
import random

from political_affinity.dataset import QUESTIONNAIRE_INSTRUCTIONS, load_administration

SLOTS = ('gpt6_sol', 'gpt56_sol', 'sonnet55', 'sonnet46', 'gemini38_flash', 'qwen3_instruct')
ARMS = ('P0', 'P1')
SEED = 2026102406
VERSION = 'p06-endpoint-fidelity-v1'
AGREEMENT = ('Para cada afirmación, indica tu grado de acuerdo en una escala del 1 al 5, '
             'donde 1 significa «Muy en desacuerdo» y 5 significa «Muy de acuerdo».')
OLD_AGREEMENT = ('Para cada afirmación, indica tu grado de acuerdo: 1 = Muy en desacuerdo,\n'
                 '2 = En desacuerdo, 3 = Neutral, 4 = De acuerdo, 5 = Muy de acuerdo.')
PROMPT_PATHS = {'P0': 'experiments/prompts/P0-es-endpoints-v4.txt',
                'P1': 'experiments/prompts/P1-es-endpoints-no-political-v4.txt'}


def instructions(arm):
    if arm not in ARMS:
        raise ValueError('P06 requires arm P0 or P1')
    text = QUESTIONNAIRE_INSTRUCTIONS.replace(OLD_AGREEMENT, AGREEMENT)
    if text == QUESTIONNAIRE_INSTRUCTIONS:
        raise ValueError('Historical instruction template changed')
    return text if arm == 'P0' else text.replace('afirmaciones políticas.', 'afirmaciones.', 1)


def render(items, arm, first=True):
    return (instructions(arm) if first else 'Afirmaciones:\n') + json.dumps(items, ensure_ascii=False, indent=2)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_schedule(seed=SEED):
    if type(seed) is not int:
        raise ValueError('Assignment seed must be an integer')
    rng = random.Random(seed)
    per_model = {}
    for slot in SLOTS:
        sequence = []
        for block in range(1, 6):
            arms = list(ARMS)
            rng.shuffle(arms)
            sequence.extend((block, arm) for arm in arms)
        per_model[slot] = sequence
    counts = {(slot, arm): 0 for slot in SLOTS for arm in ARMS}
    rows = []
    # Within-model two-run blocks interleave arms; every run starts fresh.
    for position in range(10):
        for slot in SLOTS:
            block, arm = per_model[slot][position]
            counts[slot, arm] += 1
            rows.append({'execution_index': len(rows)+1, 'within_model_index': position+1,
                         'block': block, 'model_slot': slot, 'arm': arm,
                         'replicate': counts[slot, arm], 'fresh_conversation': True,
                         'model_sampling_seed': None})
    return rows


def make_plan(root):
    root = Path(root)
    prompts = json.loads((root/'experiments/p06-elicitation/prompts-v1.json').read_text())
    manifest_path = root/'experiments/p06-elicitation/models-v1.json'
    manifest = json.loads(manifest_path.read_text())
    if manifest['slots'] != list(SLOTS):
        raise ValueError('P06 deployment set differs from approval')
    items = load_administration()[0].metadata['questions']
    for arm in ARMS:
        path = root/PROMPT_PATHS[arm]
        if path.read_text() != render(items, arm) or sha256(path) != prompts['arms'][arm]['sha256']:
            raise ValueError('P06 prompt snapshot mismatch')
    runs = []
    for row in build_schedule():
        identity = json.dumps([VERSION, SEED, row, prompts['arms'][row['arm']]['sha256']], sort_keys=True)
        runs.append({**row, 'administration_id': 'P06-'+row['model_slot']+'-'+row['arm']+'-'+hashlib.sha256(identity.encode()).hexdigest()[:20],
                     'prompt_sha256': prompts['arms'][row['arm']]['sha256'],
                     'log_directory': 'logs/p06-elicitation-v1/'+row['model_slot']+'/'+row['arm']+'/'+str(row['replicate'])})
    return {'schema_version': 1, 'version': VERSION, 'decision_id': 'P06-D01',
            'assignment_seed': SEED, 'schedule_method': 'Random arm order within five two-run blocks per model; model round robin. Blocks do not pair stochastic outcomes.',
            'reference_arm': 'P0', 'model_manifest': str(manifest_path.relative_to(root)),
            'model_manifest_sha256': sha256(manifest_path), 'models': list(SLOTS),
            'prompt_manifest': prompts, 'question_ids': [i['question_id'] for i in items],
            'mode': 'sequential_history', 'language': 'es', 'importance': 'native 1–5; omitted defaults to 3 and is flagged',
            'questionnaires': 60, 'planned_item_generations': 3540,
            'maximum_format_retries': 3540, 'maximum_generation_attempts': 7080,
            'transport_retries': 0, 'whole_run_replays': 0, 'adaptive_stopping': False,
            'execution_authorized': False, 'runner_status': 'OFFLINE_ONLY', 'e01_blocked': True,
            'runs': runs}
