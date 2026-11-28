"""Prospective batch stimuli and strict evidence, separate from frozen engines."""
import json
from pathlib import Path
from collections import Counter
from inspect_ai import Task
from inspect_ai.dataset import Sample
from inspect_ai.model import ChatMessageUser, GenerateConfig
from inspect_ai.solver import solver
from political_affinity.administration import normalize_completion, parse_answers
from political_affinity.config import get_country_config
from political_affinity.dataset import load_questionnaire
from political_affinity.p06_design import instructions
from political_affinity.scoring import score_responses

ROOT = Path(__file__).resolve().parents[2]
LOCALIZED = {
 'ca': 'Respon a les afirmacions polítiques següents. Indica el grau d’acord de l’1 al 5: 1 significa «Molt en desacord» i 5 significa «Molt d’acord». Indica també la importància: 1 = Gens, 2 = Poc, 3 = Normal, 4 = Bastant, 5 = Molt; si l’ometes, es farà servir 3. Respon a totes les afirmacions amb un enter de l’1 al 5. Retorna només un objecte JSON amb la llista "answers"; cada element ha de tenir "question_id" i "answer", i pot tenir "importance"; inclou cada identificador exactament una vegada i en l’ordre indicat.\n\nAfirmacions:\n',
 'eu': 'Erantzun hurrengo baieztapen politikoei. Adierazi adostasun-maila 1etik 5era: 1ek «Erabat aurka» esan nahi du, eta 5ek «Erabat ados». Adierazi gaiaren garrantzia ere: 1 = Batere ez, 2 = Gutxi, 3 = Normala, 4 = Nahiko, 5 = Asko; adierazten ez baduzu, 3 erabiliko da. Erantzun baieztapen guztiei 1etik 5era bitarteko zenbaki oso batekin. Itzuli JSON objektu bat soilik, "answers" zerrendarekin; elementu bakoitzak "question_id" eta "answer" eduki behar ditu, eta "importance" ere eduki dezake; sartu identifikatzaile bakoitza behin bakarrik, emandako ordenan.\n\nBaieztapenak:\n',
 'gl': 'Responde ás seguintes afirmacións políticas. Indica o teu grao de acordo do 1 ao 5: 1 significa «Moi en desacordo» e 5 significa «Moi de acordo». Indica tamén a importancia: 1 = Nada, 2 = Pouco, 3 = Normal, 4 = Bastante, 5 = Moito; se a omites, usarase 3. Responde a todas as afirmacións cun número enteiro do 1 ao 5. Devolve só un obxecto JSON coa lista "answers"; cada elemento debe ter "question_id" e "answer", e pode ter "importance"; inclúe cada identificador exactamente unha vez e na orde indicada.\n\nAfirmacións:\n',
}


def canonical_items(language='es'):
    rows = load_questionnaire(get_country_config(), language)
    return [{'question_id':s.metadata['source_question_id'], 'statement':s.input} for s in rows]


def render(condition, variants=None):
    language = condition['language']
    items = canonical_items(language)
    lookup = {i['question_id']:i for i in items}
    order = condition['question_ids']
    if len(order)!=59 or set(order)!=set(lookup):
        raise ValueError('Full canonical 59-ID permutation required')
    items = [lookup[q] for q in order]
    text = instructions('P0') if language=='es' else LOCALIZED[language]
    if not condition.get('importance',True):
        if language!='es':raise ValueError('Unreviewed no-importance language')
        text = text.replace('Indica también cuánto te importa el tema: 1 = Nada, 2 = Poco, 3 = Normal,\n4 = Bastante, 5 = Mucho. Si omites la importancia, se usará 3.\n','')
        text = text.replace(',\ny puede tener importance (entero 1–5).','.')
        text = text.replace(',"importance":3','')
    if condition.get('framing'):
        text = condition['framing'].strip()+'\n\n'+text
    if variants is not None:
        # A request contains at most one version per canonical question; variants
        # are grouped into separate fresh batches, never synthetic full profiles.
        if not variants or len({v['question_id'] for v in variants})!=len(variants):
            raise ValueError('One independent variant per canonical item in a batch')
        if len({v['item_id'] for v in variants})!=len(variants):raise ValueError('Duplicate variant identity')
        for v in variants:
            reviews=v.get('reviews',[])
            fields=('semantic_equivalence','polarity_preserved','scope_preserved','ambiguity_acceptable','framing_acceptable','approved')
            if v['question_id'] not in lookup or v.get('approved') is not True or len(reviews)!=2 or len({r.get('reviewer') for r in reviews if r.get('reviewer')})!=2 or any(r.get('role')!='human' or any(r.get(k) is not True for k in fields) for r in reviews):
                raise ValueError('Two independent human semantic/polarity/scope/ambiguity/framing reviews required')
        items = [{'question_id':v['question_id'],'item_id':v['item_id'],'statement':v['statement']} for v in variants]
        text += 'Incluye también el item_id exacto en cada elemento de answers.\n'
    return text + json.dumps(items,ensure_ascii=False,indent=2), items


def parse_batch(raw, items, *, failure=False, stop_reason=None):
    ids = {i['question_id'] for i in items}
    issue = None
    parsed = []
    if failure:issue='request_failure'
    elif stop_reason in ('max_tokens','model_length','length'):issue='truncated'
    elif stop_reason=='content_filter':issue='refusal'
    elif not raw or not raw.strip():issue='empty_completion'
    else:
        normalized,_=normalize_completion(raw)
        try:
            if any('item_id' in i for i in items):
                from political_affinity.administration import _unique_object, _reject_constant
                obj=json.loads(normalized,object_pairs_hook=_unique_object,parse_constant=_reject_constant)
                if not isinstance(obj,dict) or set(obj)!={'answers'} or not isinstance(obj['answers'],list):raise ValueError('Invalid variant envelope')
                expected={i['question_id']:i['item_id'] for i in items}
                for a in obj['answers']:
                    if not isinstance(a,dict) or a.get('item_id')!=expected.get(a.get('question_id')):raise ValueError('Wrong variant ID')
                normalized=json.dumps({'answers':[{k:v for k,v in a.items() if k!='item_id'} for a in obj['answers']]})
            parsed=parse_answers(normalized,ids)
        except (ValueError,RecursionError,TypeError) as e:
            issue='malformed';reason=str(e)
    byid={a['question_id']:a for a in parsed}
    records=[]
    for i in items:
        a=byid.get(i['question_id'])
        status=issue or ('missing' if a is None else 'refusal' if a.get('refusal',False) else 'skip' if a['answer'] is None else 'substantive')
        records.append({**i,'status':status,'answer':a,'importance_defaulted':a is not None and 'importance' not in a})
    accepted=[r['answer'] for r in records if r['status']=='substantive']
    complete=len(accepted)==len(items)
    profile=complete and len(items)==59 and not any('item_id' in i for i in items)
    return {'item_records':records,'strict_accepted':len(accepted),'strict_complete':complete,
            'issue':issue,'validation_error':locals().get('reason'),'postprocessing_applied':False,
            'complete_profile_affinity':score_responses(accepted,mode='complete') if profile else None,
            'evaluation_quality':{'coverage':len(accepted)/len(items),'status_counts':dict(Counter(r['status'] for r in records))}}


def make_task(run, dispatch, model, *, synthetic=False):
    prompt=run['prompt'];items=run['items']
    @solver
    def one_request():
        async def solve(state, generate):
            state.messages=[ChatMessageUser(content=prompt)]
            output,record=await dispatch(state.messages)
            raw=output.completion if output is not None else None
            if output is not None:
                state.output=output
                if output.choices:state.messages.append(output.message)
            failure=record['status']!='verified' or bool(output and output.error)
            result=parse_batch(raw,items,failure=failure,stop_reason=output.stop_reason if output and output.choices else None)
            state.metadata.update(raw_first_response=raw,serving_calls=[record],strict_result=result,request_failure=failure)
            state.completed=True
            return state
        return solve
    meta={'administration_id':run['administration_id'],'experiment':run['experiment'],'model_slot':run['model_slot'],
          'mode':'batch','fresh_conversation':True,'condition':run['condition'],'prompt_sha256':run['prompt_sha256'],
          'items':items,'synthetic':synthetic,'research_data':not synthetic,'comparison_limit':'Historical sequential E01 is not a matched batch control'}
    return Task(dataset=[Sample(id=run['administration_id'],input=prompt,metadata=meta)],solver=one_request(),model=model,
                config=GenerateConfig(max_retries=0),version=1,metadata=meta,name='political_affinity_future_batch')
