"""Sequential, selected Phase 11 release regression; never run live smoke commands."""
from __future__ import annotations
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
import sys

from common import ROOT, ReleaseError, candidate_tree, new_directory, require_source_audit, write_json, capture, sha256

# Explicit modules: no discovery of old manual/cloud/live persistence smoke functions.
UNIT = {
    'agent-integration-security': '''core.integration_test ai_frameworks.langgraph_agent.performance_test
        ai_frameworks.observability.agent_metrics_test ai_frameworks.observability.compatibility_test
        ai_frameworks.langgraph_agent.security_test ai_frameworks.langgraph_agent.multi.retrieval_test
        ai_frameworks.langgraph_agent.multi.engine_test ai_frameworks.langgraph_agent.multi.graph_test
        chat.approval_policy_test ai_frameworks.langgraph_agent.mcp_local.protocol_test'''.split(),
    'advanced-agent': [('ai_frameworks.langgraph_agent.advanced.' + name + '_test') for name in
        ('state','lifecycle','limits','owner_context','cancellation','validation','combined_integration','engine','graph','planner_compat')],
}
DJANGO = {
    'durable-mcp-api': '''core.integration_api_test ai_frameworks.observability.agent_integration_test
        ai_frameworks.observability.tests ai_frameworks.observability.benchmark_recording_test
        ai_frameworks.llamaindex_observability_test chat.approval_test chat.multi_test chat.durable_test
        ai_frameworks.langgraph_agent.mcp_local.integration_test ai_frameworks.langgraph_agent.advanced.api_integration_test
        ai_frameworks.langgraph_agent.advanced.owner_context_integration_test'''.split(),
    'retrieval-scope': '''knowledge.document_scope_test knowledge.retrieval_test ai_frameworks.langgraph_benchmark_scope_test
        ai_frameworks.custom_benchmark_scope_test ai_frameworks.langchain_benchmark_scope_test ai_frameworks.llamaindex_benchmark_scope_test'''.split(),
    'framework-compatibility': '''core.jwt_authentication_test ai_frameworks.langflow.security_test ai_frameworks.langflow.rag_security_test
        ai_frameworks.langflow.rag_integration_test ai_frameworks.langgraph_streaming_regression_test chat.attachment_regression_test
        ai_frameworks.llamaindex_dispatcher_test ai_frameworks.langflow_benchmark_dispatcher_test ai_frameworks.langflow_benchmark_api_test
        ai_frameworks.langflow.client_test ai_frameworks.langflow.context_test ai_frameworks.langflow.rag_client_test
        ai_frameworks.langflow.rag_test ai_frameworks.langflow_benchmark_test ai_frameworks.langflow_evaluation_test
        ai_frameworks.langflow_preflight_test ai_frameworks.llamaindex_benchmark_test ai_frameworks.llamaindex_engine_test
        ai_frameworks.llamaindex_evaluation_test ai_frameworks.llamaindex_rag_test ai_frameworks.llamaindex_splitter_test'''.split(),
    'generation-worker': '''artifacts.worker_regression_test artifacts.worker_cancellation_test artifacts.worker_concurrency_test'''.split(),
    'historical-evaluation': [('ai_frameworks.evaluation.' + name) for name in (
        'tests','scoped_import_test','scoped_capture_test','scoped_aggregator_test','scope_metadata_test',
        'quality_grouping_test','dataset_scope_test','application_evaluator_integrated_test',
        'extraction_pipeline_test','evaluator_metadata_test','import_evaluation_v2_test')],
}
FRONTEND = (
    ('integration', '.integration-test-build', ['systemIntegration.test.cjs']),
    ('evaluation', '.evaluation-test-build', ['evaluationScope.test.cjs','evaluationVersion.test.cjs']),
    ('chat-stream', '.chat-stream-test-build', ['chatStream.test.cjs','advancedChatStream.test.cjs','mcpChatStream.test.cjs']),
    ('chat-attachment', '.chat-attachment-test-build', ['chatAttachmentValidation.test.cjs']),
)
BACKEND = ['docker','compose','exec','-T', '-e','RAG_LANGSMITH_ENABLED=false', '-e','RAG_LANGFUSE_ENABLED=false',
           '-e','LANGSMITH_TRACING=false','-e','LANGCHAIN_TRACING_V2=false','-e','AI_PROVIDER=ollama',
           '-e','EMBEDDING_PROVIDER=ollama','-e','RAG_AGENT_TOOL_TRANSPORT=native', 'backend', 'python']
FRONT = ['docker','compose','exec','-T','frontend']
PREFLIGHT = """from django.db import connection; import json; name=connection.settings_dict['NAME']; test=connection.creation._get_test_db_name(); c=connection.cursor(); c.execute('SELECT 1 FROM pg_database WHERE datname=%s',[test]); exists=bool(c.fetchone()); c.close(); print('RELEASE_DB='+json.dumps([name,test,exists]))"""


def preflight():
    result = capture(BACKEND + ['manage.py','shell','-c',PREFLIGHT], timeout=60)
    lines = [line for line in result.splitlines() if line.startswith('RELEASE_DB=')]
    if len(lines) != 1 or json.loads(lines[0].split('=',1)[1]) != ['ragdb','test_ragdb',False]:
        raise ReleaseError('Expected ragdb and absent test_ragdb. Refusing to create/reuse an existing test DB.')


IDLE = """from chat.models import AgentRun,AgentApproval; from artifacts.jobs import GenerationJob; from knowledge.models import KnowledgeDocument; import json; print('RELEASE_IDLE='+json.dumps([AgentRun.objects.filter(status__in=['queued','running','awaiting_approval']).count(),AgentApproval.objects.filter(status__in=['pending','approved']).count(),GenerationJob.objects.filter(status__in=['queued','running']).count(),KnowledgeDocument.objects.filter(status='processing').count()]))"""


def require_idle():
    result=capture(BACKEND+['manage.py','shell','-c',IDLE],timeout=60)
    lines=[line for line in result.splitlines() if line.startswith('RELEASE_IDLE=')]
    if len(lines)!=1 or json.loads(lines[0].split('=',1)[1])!=[0,0,0,0]:
        raise ReleaseError('Active jobs, runs, approvals or document ingestion remain. Do not run regression concurrently with live work.')


def parse_test_summary(text, kind):
    if kind == 'python':
        match = re.search(r'^Ran (\d+) tests? in ', text, re.M)
        if not match or not re.search(r'^OK\s*$', text, re.M):
            raise ReleaseError('Python summary missing or contains skips/failures.')
        count = int(match.group(1))
    elif kind == 'node':
        counts = {name:int(number) for name,number in re.findall(r'^# (tests|pass|fail|cancelled|skipped|todo) (\d+)\s*$',text,re.M)}
        if set(counts) != {'tests','pass','fail','cancelled','skipped','todo'} or counts['tests'] != counts['pass'] or any(counts[n] for n in ('fail','cancelled','skipped','todo')):
            raise ReleaseError('Node summary missing or not fully passing.')
        count = counts['tests']
    else:
        raise ValueError(kind)
    if count <= 0:
        raise ReleaseError('No tests executed.')
    return count


def run_suite(directory, label, args, kind=None, timeout=1800):
    log = directory / (label + '.log')
    with log.open('wb') as stream:
        try:
            result = subprocess.run(args, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=stream,
                                    stderr=subprocess.STDOUT, timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            raise ReleaseError(f'{label} could not finish. Inspect private log; do not run another DB test until the previous process has stopped.') from None
    if result.returncode:
        raise ReleaseError(f'{label} failed (exit {result.returncode}); see {log.name}.')
    count = parse_test_summary(log.read_text(encoding='utf-8', errors='replace'),kind) if kind else None
    print(f'{label}: PASS' + (f' ({count} tests)' if count is not None else ''), flush=True)
    return {'suite': label, 'status': 'pass', 'tests': count, 'log': log.name, 'sha256':sha256(log)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report_directory', help='New private directory outside the repository')
    args = parser.parse_args()
    directory = new_directory(args.report_directory)
    report = {'schema':'release-regression-v1','created_utc':dt.datetime.now(dt.timezone.utc).isoformat(),
              'status':'incomplete','suites':[]}
    write_json(directory/'summary.json',report)
    def run(label, command, kind=None, timeout=1800):
        report['current_suite'] = label
        write_json(directory/'summary.json',report)
        report['suites'].append(run_suite(directory,label,command,kind,timeout))
        write_json(directory/'summary.json',report)
    try:
        report['candidate'] = candidate_tree()
        if report['candidate']['branch'] in ('phase13-production-ai-engineering','phase15-ai-evaluation-quality'):
            raise ReleaseError('Use scripts/release/regression.ps1 for Phase 13 release evidence.')
        report['source_audit'] = require_source_audit()
        write_json(directory/'summary.json',report)
        run('compose-config',['docker','compose','config','--quiet'],timeout=60)
        preflight()
        require_idle()
        run('release-tooling',[sys.executable,'-m','unittest','discover','-s','scripts/release','-p','test_*.py'],'python',60)
        for label, modules in UNIT.items():
            run(label,BACKEND+['-m','unittest',*modules],'python')
        for label, modules in DJANGO.items():
            # Keep Django interactive with closed stdin: an unexpected existing
            # test DB must fail rather than be automatically clobbered.
            preflight()
            run(label,BACKEND+['manage.py','test',*modules,'--verbosity','1'],'python')
            preflight()
        run('django-check',BACKEND+['manage.py','check'],timeout=120)
        run('migration-check',BACKEND+['manage.py','makemigrations','--check','--dry-run'],timeout=120)
        for name, build, tests in FRONTEND:
            run('compile-'+name, FRONT+['npx','--no-install','tsc','-p',f'tsconfig.{name}-test.json'],timeout=180)
            run('marker-'+name,FRONT+['node','-e',f"require('node:fs').writeFileSync('{build}/package.json', JSON.stringify({{type:'commonjs'}}))"],timeout=60)
            run('frontend-'+name,FRONT+['node','--test',*['tests/'+test for test in tests]],'node',180)
        run('frontend-build',FRONT+['npm','run','build'],timeout=300)
        if candidate_tree() != report['candidate']:
            raise ReleaseError('Source changed during regression. Results are not a release gate.')
        report['status'] = 'pass'
    except (ReleaseError,OSError,ValueError,KeyError,TypeError) as exc:
        report['status'] = 'failed'
        report['error'] = str(exc) if isinstance(exc,ReleaseError) else type(exc).__name__
        print('RELEASE REGRESSION FAILED:', report['error'], file=sys.stderr)
    finally:
        report['test_executions'] = sum(row['tests'] or 0 for row in report['suites'])
        write_json(directory/'summary.json',report)
    print('Test executions:',report['test_executions'])
    return 0 if report['status']=='pass' else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except ReleaseError as exc:
        sys.exit(str(exc))
