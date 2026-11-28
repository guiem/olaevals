"""Approved E01 endpoint-only elicitation, byte-identical to saved P06 P0 v4.

The legacy baseline_v3 module name is retained for import compatibility only.
"""
from political_affinity.p06_design import render

PROMPT_PATH = 'experiments/prompts/P0-es-endpoints-v4.txt'
PROMPT_VERSION = 'es-endpoints-json-sequential-history-v4/instructions-once-canonical'


def render_request(items, option_order='canonical', include_instructions=True):
    if option_order != 'canonical':
        raise ValueError('E01 requires canonical endpoint and question order')
    return render(items, 'P0', first=include_instructions)
