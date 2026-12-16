"""Build a privacy-minimized V2 bundle for the approved controlled run only."""
import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from .result_aggregator import IDENTITY, capture_key, validate_abstention_profile
from .scope_metadata import validate_capture_scope, get_result_scope_metadata

SCHEMA_VERSION = 'evaluation-bundle-v2'
PROFILE = 'controlled-integrated-evaluator-v1'
EXTRACTION_PROFILE = 'answer-extraction-hybrid-v2-experimental'
MANIFEST_SHA = 'b0c9a1a05693cfd7890e25bee269d58090ba102245143157ba15c0b84f6374d1'
CAPTURE_SHA = '7c79895408f8349492124b74a21a9c48751c3a184ce9af929ed250ab92e5a477'
QUALITY_SHA = 'e5752ed30fe8f66623bc71de7e85725f80551716dd7d0308883c2aee99dd02fb'
ARTIFACT_SHA = '4f1a74ed936b67fbb9e28e7be181fef6128f3bf6b569abf398a757ab5de75208'
PROFILES = {'context_precision':'ragas-native-v1', 'context_recall':'reviewed-reference-recall-retry-v1', 'faithfulness':'answer-faithfulness-single-retry-v1', 'factual_correctness':'answer-factual-correctness-bidirectional-v1', 'answer_relevancy':'ragas-native-v1'}
METRIC_FIELDS = ('metric_profile','judge_model','embedding_model','strictness','score','status','duration_seconds','retry_policy','score_origin','error_type','score_provisional','review_required','logical_calls','total_attempts','validation_failure_count','recovered_claims','extraction_profile','extraction_status','answer_claim_count','reference_claim_count','supported_claims','unsupported_claims','supported_answer_claims','covered_reference_claims','precision','recall','confirmed_refusal')
QUALITY_FIELDS = ('provider','quality_profile','source_count','citation_required','citation_metrics','abstention_metrics','performance_metrics')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def read_pinned(path, digest):
    raw = Path(path).read_bytes()
    require(len(raw) <= 10*1024*1024, 'Artifact too large.')
    require(hashlib.sha256(raw).hexdigest() == digest, 'Artifact SHA-256 mismatch.')
    return raw.decode('utf-16' if raw.startswith((b'\xff\xfe',b'\xfe\xff')) else 'utf-8-sig')


def records(text, marker):
    rows = [json.loads(line.split(':',1)[1]) for line in text.splitlines() if line.startswith(marker+':')]
    require(all(isinstance(r,dict) for r in rows), 'Invalid record.')
    return rows


def indexed(rows, count):
    result = {capture_key(r):r for r in rows}
    require(len(rows)==len(result)==count, 'Missing or duplicate capture.')
    return result


def validate_metric(row):
    name = row['metric']
    require(name in PROFILES and row['metric_profile']==PROFILES[name], 'Unexpected metric profile.')
    require(row['judge_model']=='qwen2.5:3b', 'Unexpected judge.')
    require((row['embedding_model'],row['strictness']) == (('nomic-embed-text',3) if name=='answer_relevancy' else (None,None)), 'Unexpected embedding configuration.')
    status, score = row['status'],row['score']
    require(status in ('success','undefined','not_applicable'), 'Unaccepted metric status.')
    if status=='success':
        low,high=(-1.000001,1.000001) if name=='answer_relevancy' else (0,1)
        require(type(score) in (int,float) and math.isfinite(score) and low<=score<=high,'Invalid score.')
    else:
        require(score is None,'Non-numeric status must have null score.')
    for field in ('score_provisional','review_required'):
        require(type(row[field]) is bool,'Invalid review flag.')
    require(not row['score_provisional'] or (status=='success' and row['review_required']),'Invalid provisional status.')
    for field in ('logical_calls','total_attempts','validation_failure_count','recovered_claims'):
        require(type(row[field]) is int and row[field]>=0,'Invalid telemetry.')
    require(row['total_attempts']==row['logical_calls']+row['validation_failure_count'],'Invalid retry accounting.')
    require(type(row['duration_seconds']) in (int,float) and math.isfinite(row['duration_seconds']) and row['duration_seconds']>=0,'Invalid duration.')


def build_bundle(capture_path, quality_path, integrated_path):
    capture = read_pinned(capture_path,CAPTURE_SHA)
    quality = read_pinned(quality_path,QUALITY_SHA)
    integrated = read_pinned(integrated_path,ARTIFACT_SHA)
    captures = records(capture,'CAPTURE_JSON')
    for r in captures:
        r['generation_model']=r['model']
        r['retrieval_metadata']=validate_capture_scope(r)
        require(r['context_sha256']==[sha(x) for x in r['retrieved_contexts']], 'Context hash mismatch.')
    c = indexed(captures,50)
    q = indexed(records(quality,'QUALITY_JSON'),50)
    a = indexed(records(integrated,'INTEGRATED_EXTRACTION_JSON'),50)
    require(c.keys()==q.keys()==a.keys(),'Capture set mismatch.')
    m = records(integrated,'INTEGRATED_METRIC_JSON')
    require(len(m)==250,'Metric count mismatch.')
    summaries=records(integrated,'INTEGRATED_SUMMARY_JSON')
    expected={'profile':PROFILE,'mode':'full','capture_count':50,'metric_count':250,'statuses':{'success':221,'undefined':4,'not_applicable':25},'extraction_statuses':{'success':45,'not_applicable':5},'metric_profiles':PROFILES}
    require(summaries==[expected],'Unexpected run summary.')
    def provenance(row, original):
        require(row['response_sha256']==sha(original['response']) and row['capture_sha256']==CAPTURE_SHA and row['manifest_sha256']==MANIFEST_SHA and row['evaluator_profile']==PROFILE and row['judge_model']=='qwen2.5:3b','Provenance mismatch.')
    out={}
    for key,original in c.items():
        quality_row,audit=q[key],a[key]
        provenance(audit,original)
        require(quality_row['status']=='success' and quality_row['quality_profile']=='application-quality-v1' and validate_abstention_profile(quality_row)=='abstention-heuristic-v3','Invalid quality record.')
        require(quality_row['abstention_metrics']['answerable'] is original['answerable'],'Answerability mismatch.')
        require(quality_row['provider']==original['provider']=='ollama' and quality_row['source_count']==len(original['sources']),'Quality source mismatch.')
        extraction=audit['extraction']
        require(audit['status']==('success' if original['answerable'] else 'not_applicable'),'Invalid extraction audit.')
        if original['answerable']:
            require(extraction['profile']==EXTRACTION_PROFILE and extraction['logical_calls']==1 and extraction['claim_count']==len(extraction['answer_claims']),'Invalid shared extraction.')
        else:
            require(extraction is None,'Unexpected extraction.')
        out[key]={**{f:quality_row[f] for f in IDENTITY+QUALITY_FIELDS},'retrieval_metadata':get_result_scope_metadata(quality_row),'response_sha256':audit['response_sha256'],'extraction_summary':{'status':extraction['status'] if extraction else 'not_applicable','profile':EXTRACTION_PROFILE,'claim_count':extraction['claim_count'] if extraction else 0,'logical_calls':extraction['logical_calls'] if extraction else 0,'review_required':extraction['review_required'] if extraction else False},'metrics':{}}
    for row in m:
        key=capture_key(row)
        require(key in out,'Unknown metric capture.')
        provenance(row,c[key]); validate_metric(row)
        name=row['metric']; target=out[key]['metrics']
        require(name not in target,'Duplicate metric.')
        require((row['status']=='not_applicable') == (not c[key]['answerable']),'Answerability status mismatch.')
        extraction=a[key]['extraction']
        if extraction and name in ('faithfulness','factual_correctness'):
            require(row['answer_claim_count']==extraction['claim_count'],'Claim count mismatch.')
            if row['status']=='success' and not row.get('confirmed_refusal'):
                field='classifications' if name=='faithfulness' else 'precision_classifications'
                require([v['statement'] for v in row[field]]==extraction['answer_claims'],'Shared claim identity mismatch.')
        target[name]={f:row[f] for f in METRIC_FIELDS if f in row}
    require(all(set(r['metrics'])==set(PROFILES) for r in out.values()),'Incomplete metric set.')
    require(Counter(r['status'] for r in m)==expected['statuses'],'Status count mismatch.')
    require(sum(r['score_provisional'] for r in m)==12 and sum(r['review_required'] for r in m)==13,'Review count mismatch.')
    return {'schema_version':SCHEMA_VERSION,'metric_profiles':PROFILES.copy(),'response_count':50,'metric_count':250,'provenance':{'evaluator_profile':PROFILE,'capture_sha256':CAPTURE_SHA,'quality_sha256':QUALITY_SHA,'integrated_artifact_sha256':ARTIFACT_SHA,'manifest_sha256':MANIFEST_SHA,'extraction_profile':EXTRACTION_PROFILE},'responses':list(out.values())}


def run(capture,quality,integrated,output):
    bundle=build_bundle(capture,quality,integrated)
    payload=json.dumps(bundle,indent=2,ensure_ascii=True,allow_nan=False)+'\n'
    with Path(output).open('x',encoding='utf-8',newline='\n') as f:
        f.write(payload)
    print('Responses:',bundle['response_count'])
    print('Metrics:',bundle['metric_count'])
    print('Bundle SHA-256:',hashlib.sha256(Path(output).read_bytes()).hexdigest())
    print('V2 AGGREGATION: PASS')


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for name in ('capture','quality','integrated','output'):
        p.add_argument('--'+name,required=True)
    run(**vars(p.parse_args()))
