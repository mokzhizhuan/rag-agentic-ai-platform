"""Offline Phase 13 gate. Hosted CI and browser acceptance are operator attestations."""
from __future__ import annotations
import json
from datetime import datetime
import re
from pathlib import Path
from common import ReleaseError, sha256
from backup import read_json
from gate import verify_regression, verify_restore
from suite_inventory import BRANCH, PHASE15_BRANCH

LIVE_FILES = ('live.json','worker.json','events.json','resources.txt','host-memory.json','runtime-resources.txt')
CHECKS = {'configured_cache','correlation_ids','database','diagnostics_protected','keycloak_reachable',
          'legacy_health','liveness','no_store','ollama_reachable','readiness'}
CI_URL = re.compile(r'https://github\.com/mokzhizhuan/rag-agentic-ai-platform/actions/runs/[0-9]+(?:/attempts/[0-9]+)?')


def require(condition, message):
    if not condition:
        raise ReleaseError(message)


def report_json(path):
    # Windows PowerShell 5.1 Set-Content -Encoding UTF8 emits a BOM.
    return json.loads(path.read_text(encoding='utf-8-sig'))


def verify_live(directory, candidate):
    directory=Path(directory)
    summary=read_json(directory/'summary.json')
    require(summary.get('schema')=='phase13-live-v1' and summary.get('status')=='pass' and
            summary.get('candidate')==candidate and summary.get('runtime_verified') is True,
            'Live verification is not bound to the committed candidate.')
    files=summary.get('files',{})
    require(isinstance(files,dict) and set(files)==set(LIVE_FILES),'Live report inventory is incomplete.')
    for name in LIVE_FILES:
        path=directory/name
        require(not path.is_symlink() and path.is_file() and path.stat().st_size>0 and sha256(path)==files[name],
                'Live report missing or altered: '+name)
    live=report_json(directory/'live.json')
    require(live.get('status')=='pass' and live.get('paid_calls') is False and live.get('checks')==dict.fromkeys(CHECKS,True),
            'Required local HTTP acceptance checks failed.')
    require(live.get('dependencies')=={'cache':True,'database':True},'Required dependency checks failed.')
    probes=live.get('local_probes',[])
    require(len(probes)==3 and {p.get('component') for p in probes}=={'keycloak','ollama','langflow'} and
            all(p.get('status')=='reachable' for p in probes),'Normal-mode Keycloak, Ollama and Langflow connectivity is required.')
    ids=live.get('request_ids',[])
    require(len(ids)==3 and len(set(ids))==3 and all(re.fullmatch(r'[a-f0-9]{32}',i) for i in ids),'Invalid request correlation evidence.')
    events=report_json(directory/'events.json')
    require(isinstance(events,list) and len(events)==3 and {e.get('correlation_id') for e in events}==set(ids) and
            all(e.get('event')=='http.completed' and e.get('status')==200 and e.get('method')=='GET' for e in events) and
            sorted(e.get('route') for e in events)==['api/health/live/','api/health/live/','api/health/ready/'],
            'Correlated HTTP events are incomplete or invalid.')
    worker=report_json(directory/'worker.json')
    require(worker.get('status')=='pass' and worker.get('broker_reachable') is True and
            worker.get('activity',{}).get('status')=='observed' and worker['activity'].get('state') in ('idle','running'),
            'Worker activity or Redis broker evidence failed.')
    host=report_json(directory/'host-memory.json')
    for total,free in [('TotalVisibleMemorySize','FreePhysicalMemory'),('TotalVirtualMemorySize','FreeVirtualMemory')]:
        require(type(host.get(total)) is int and type(host.get(free)) is int and 0<=host[free]<=host[total] and host[total]>0,
                'Invalid host memory snapshot.')
    return summary


def verify(work, evidence, backup):
    work,evidence,backup=map(Path,(work,evidence,backup))
    candidate=read_json(work/'candidate.json')
    phase15 = candidate.get('branch') == PHASE15_BRANCH
    require(candidate.get('branch') in (BRANCH, PHASE15_BRANCH) and all(re.fullmatch(r'[a-f0-9]{40,64}',candidate.get(k,'')) for k in ('head','tree')),
            'Unexpected Phase 13 candidate.')
    attestation=read_json(work/'attestation.json')
    require(attestation.get('ci_commit')==candidate['head'] and CI_URL.fullmatch(attestation.get('ci_run_url','')) and
            all(attestation.get(k) is True for k in ('hosted_ci','browser_acceptance','private_backup')),
            'Exact-commit hosted CI, browser and private backup confirmations required.')
    total=verify_regression(evidence,candidate['tree'],phase13=True,phase15=phase15,candidate=candidate)
    restored=verify_restore(backup,candidate)
    live=verify_live(work/'live',candidate)
    restored_time=datetime.fromisoformat(restored['verified_utc'])
    live_time=datetime.fromisoformat(live['created_utc'])
    require(restored_time.tzinfo is not None and live_time.tzinfo is not None and live_time>=restored_time,
            'Collect final live evidence after isolated restore verification and normal restart.')
    return {'schema':'phase15-gate-v1' if phase15 else 'phase13-gate-v1','status':'pass','candidate':candidate,'test_executions':total,
            'ci_run_url':attestation['ci_run_url'],'ci_verification':'operator-attested; not an API-verified run',
            'browser_verification':'operator-attested local application checks',
            'evidence_hashes':{'regression_summary':sha256(evidence/'summary.json'),
                               'backup_manifest':sha256(backup/'manifest.json'),
                               'restore_report':sha256(backup/'restore-report.json'),
                               'live_summary':sha256(work/'live'/'summary.json')},
            'scope':'Local development checkpoint; verified logical restore and correlated operational reports; no production deployment or comprehensive security audit.'}
