"""Hosted CI only: disposable project, synthetic inputs, no provider credentials."""
from __future__ import annotations
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts/release'))
import common
import suite_inventory
import regression


def run(args, *, capture=False, timeout=1800):
    return subprocess.run(args, cwd=ROOT, check=True, timeout=timeout,
                          stdin=subprocess.DEVNULL, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def hosted_project():
    if (os.environ.get('GITHUB_ACTIONS') != 'true' or
            os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted' or
            Path(os.environ.get('GITHUB_WORKSPACE', '')).resolve() != ROOT):
        raise common.ReleaseError('CI must run on a disposable GitHub-hosted runner.')
    run_id, attempt = (os.environ.get(key, '') for key in ('GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT'))
    if not all(re.fullmatch(r'[0-9]+', value) for value in (run_id, attempt)):
        raise common.ReleaseError('Invalid hosted run identity.')
    if any((ROOT / name).exists() for name in ('.env', 'secrets')):
        raise common.ReleaseError('Refusing to use an existing private configuration.')
    return f'rag-ci-{run_id}-{attempt}'


def prepare(project):
    # Fresh checkout only; never copy from a developer's private files.
    settings = dict(line.split('=', 1) for line in (ROOT / '.env.example').read_text().splitlines()
                    if re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', line))
    settings.update(POSTGRES_PASSWORD='synthetic-ci-db-password', DJANGO_SECRET_KEY='synthetic-ci-django-not-for-production',
                    KEYCLOAK_ADMIN_PASSWORD='synthetic-ci-keycloak-password',
                    LANGFLOW_SUPERUSER_PASSWORD='synthetic-ci-langflow-password',
                    OLLAMA_BASE_URL='http://127.0.0.1:1', COMPOSE_PROFILES='',
                    # Every test names the roles of its people. The few that need shadow mode say so themselves.
                    RAG_ACCESS_MODE='enforce', RAG_ISOLATED_DEVELOPMENT='1')
    # Remove inherited values that could override our synthetic dotenv file.
    for key in settings.keys() | {'COMPOSE_FILE','COMPOSE_ENV_FILES','COMPOSE_DISABLE_ENV_FILE',
                                  'OPENAI_API_KEY','LANGSMITH_API_KEY','LANGFUSE_PUBLIC_KEY',
                                  'LANGFUSE_SECRET_KEY','LANGFLOW_API_KEY','LANGCHAIN_API_KEY'}:
        os.environ.pop(key, None)
    os.environ.update(COMPOSE_PROJECT_NAME=project, COMPOSE_PROFILES='',
                      COMPOSE_FILE='docker-compose.yml:scripts/operations/ci-compose.yml')
    (ROOT / '.env').write_text(''.join(f'{key}={value}\n' for key,value in settings.items()), encoding='utf-8')
    (ROOT / 'secrets').mkdir()
    for name in common.SECRET_FILES:
        (ROOT / 'secrets' / name).touch(exist_ok=False)


def assert_compose():
    run(['docker','compose','--profile','phase13-cache','--profile','phase13-tasks','--profile','phase13-legacy','config','--quiet'], timeout=120)
    desired = json.loads((ROOT/'scripts/operations/runtime-settings.json').read_text())
    previous = {key:os.environ.get(key) for key in desired}
    try:
        os.environ.update(desired)
        rendered = json.loads(run(['docker','compose','config','--format','json'],capture=True,timeout=120))
        services = rendered['services']
        if set(services) != {'db','redis-cache','redis-broker','backend','celery-worker','frontend','keycloak','langflow'}:
            raise common.ReleaseError('Unexpected optimized service selection.')
        for key,value in desired.items():
            if key != 'COMPOSE_PROFILES' and services['backend']['environment'].get(key) != value:
                raise common.ReleaseError('Optimized backend configuration mismatch: '+key)
        if rendered['networks']['default'].get('internal') is not True:
            raise common.ReleaseError('CI default network is not internal.')
    finally:
        for key,value in previous.items():
            if value is None: os.environ.pop(key,None)
            else: os.environ[key]=value


def main():
    project = hosted_project()
    # Fail before build or provider startup if tracked private paths or key-like values exist.
    common.require_source_audit()
    commit = common.git('rev-parse','HEAD')
    if commit != os.environ.get('GITHUB_SHA'):
        raise common.ReleaseError('Checkout does not match hosted run SHA.')
    prepare(project)
    plan = suite_inventory.load(public=True)
    plan['frontend_groups'].extend([suite_inventory.WORKSPACE_CONTRACT_TESTS, suite_inventory.REQUEST_POLLING_TESTS, suite_inventory.WORKFLOW_CONTRACT_TESTS, suite_inventory.CONNECTION_TESTS, suite_inventory.DASHBOARD_TESTS])
    backend, front = plan['backend'], regression.FRONT
    rows = []
    failed = False
    with tempfile.TemporaryDirectory(prefix='rag-ci-report-') as tmp:
        directory=Path(tmp)
        def suite(label,args,kind=None,timeout=1800):
            try:
                rows.append(regression.run_suite(directory,label,args,kind,timeout))
            except common.ReleaseError:
                # Synthetic test logs are useful for fixing CI, but never publish local reports.
                log=directory/(label+'.log')
                if log.exists():
                    print(log.read_text(encoding='utf-8',errors='replace')[-12000:],flush=True)
                raise
        def db_guard():
            result = run(backend+['manage.py','shell','--no-imports','-c',regression.PREFLIGHT],capture=True,timeout=60)
            lines=[line for line in result.splitlines() if line.startswith('RELEASE_DB=')]
            if len(lines)!=1 or json.loads(lines[0].split('=',1)[1])!=['ragdb','test_ragdb',False]:
                raise common.ReleaseError('Unexpected disposable test database state.')
        try:
            assert_compose()
            # Build while registry access is available; no app container runs yet.
            run(['docker','compose','build','backend','frontend'],timeout=1500)
            run(['docker','compose','up','-d','--no-deps','--wait','--wait-timeout','180','db'],timeout=240)
            run(['docker','compose','up','-d','--no-deps','--wait','--wait-timeout','180','backend','frontend'],timeout=300)
            active=set(run(['docker','compose','ps','--status','running','--services'],capture=True,timeout=30).splitlines())
            if active!={'db','backend','frontend'}:
                raise common.ReleaseError('Unexpected running services in hosted CI.')
            # Validate real PID-1 enforcement, not merely the YAML field.
            priv=run(['docker','compose','exec','-T','backend','grep','NoNewPrivs','/proc/1/status'],capture=True,timeout=30)
            if not re.fullmatch(r'NoNewPrivs:\s+1\s*',priv):
                raise common.ReleaseError('CI backend privilege restriction inactive.')
            suite('release-tooling',[sys.executable,'-B','-m','unittest','discover','-s','scripts/release','-p','test_*.py'],'python',120)
            # Runs on the runner itself: the backend image has no Docker.
            suite('staging-compose',[sys.executable,'-B','-m','unittest','discover','-s','scripts/operations','-p','staging_compose_test.py'],'python',120)
            suite('backup',[sys.executable,'-B','-m','unittest','discover','-s','scripts/operations','-p','backup_test.py'],'python',120)
            # PyYAML is already installed in the backend image; mount the synthetic checkout,
            # with no network and no secret mounts in this separate validation process.
            image=run(['docker','compose','images','-q','backend'],capture=True,timeout=30).strip()
            if not re.fullmatch(r'(?:sha256:)?[0-9a-f]{12,64}',image):
                raise common.ReleaseError('Unexpected backend image identity.')
            suite('phase13-runtime-source',['docker','run','--rm','--pull','never','--network','none','--read-only',
                  '--tmpfs','/tmp','--cap-drop','ALL','--security-opt','no-new-privileges',
                  '--mount',f'type=bind,src={ROOT},dst=/repo,readonly','--workdir','/repo','--entrypoint','python',image,
                  '-B','-m','unittest','discover','-s','scripts/operations','-p','runtime_source_test.py'],'python',120)
            suite('dependency-check',backend+['-m','pip','check'],timeout=120)
            for label,modules in plan['unit'].items():
                suite(label,backend+['-m','unittest',*modules],'python')
            for label,modules in plan['django'].items():
                db_guard()
                suite(label,backend+['manage.py','test',*modules,'--verbosity','1'],'python')
                db_guard()
            db_guard()
            suite('phase14-workflows',backend+['manage.py','test','enterprise_workflows.validation_test','enterprise_workflows.integration_test','knowledge.answer_grounding_test','--verbosity','1'],'python')
            db_guard()
            suite('phase15-quality',backend+['manage.py','test','ai_frameworks.evaluation.quality_contract_test','ai_frameworks.evaluation.grounded_capture_test','ai_frameworks.evaluation.graph_flow_grounding_test','ai_frameworks.evaluation.question_intent_test','ai_frameworks.evaluation.quality_integration_test','--verbosity','1'],'python')
            db_guard()
            suite('phase16-capabilities',backend+['manage.py','test','ai_frameworks.capabilities_test','core.capability_api_test','core.provider_catalog_test','--verbosity','1'],'python')
            db_guard()
            suite('phase16-unified-execution',backend+['manage.py','test','ai_frameworks.unified_execution_test','ai_frameworks.unified_database_test','--verbosity','1'],'python')
            db_guard()
            suite('phase16-enterprise-workflows',backend+[
                'manage.py','test',
                'enterprise_workflows.bindings_test',
                'enterprise_workflows.synthesis_test',
                'enterprise_workflows.langflow_integrity_test',
                'enterprise_workflows.schema_two_integration_test',
                'enterprise_workflows.real_evidence_integration_test',
                'enterprise_workflows.configurable_test',
                'enterprise_workflows.runtime_contracts_test',
                'enterprise_workflows.execution_contracts_test',
                'enterprise_workflows.schema_three_integration_test.SchemaThreeTests',
                'enterprise_workflows.schema_three_evidence_test.SchemaThreeEvidenceTests',
                'enterprise_workflows.governed_tools_test',
                'enterprise_workflows.schema_four_integration_test.SchemaFourTests',
                'enterprise_workflows.artifact_workflow_test',
                'enterprise_workflows.schema_five_integration_test.SchemaFiveTests',
                'core.lifecycle_test.LifecycleTests',
                'core.quality_provenance_test.QualityProvenanceTests',
                'core.quality_provenance_test.QualityProvenanceExportTests',
                '--verbosity','1'],'python')
            db_guard()
            suite('phase16-cross-surface',backend+['manage.py','test','core.cross_surface_integration_test','--verbosity','1'],'python')
            suite('phase16-document-completion',backend+['manage.py','test','artifacts.document_completion_test','--verbosity','1'],'python')
            db_guard()
            suite('phase16-advanced-ai',backend+['manage.py','test',*suite_inventory.ADVANCED_AI_TESTS,'--verbosity','1'],'python')
            db_guard()
            run(['docker','compose','up','-d','--no-deps','--wait','--wait-timeout','60','redis-cache'],timeout=180)
            suite('shared-cooldowns',['docker','compose','exec','-T','-e','RAG_TEST_REDIS=redis-cache:6379','backend','python',
                  'manage.py','test',*suite_inventory.SHARED_COOLDOWN_TESTS,'--verbosity','1'],'python',180)
            db_guard()
            suite('django-check',backend+['manage.py','check'],timeout=120)
            suite('migration-check',backend+['manage.py','makemigrations','--check','--dry-run'],timeout=120)
            for name,build,tests in plan['frontend_groups']:
                suite('compile-'+name,front+['npx','--no-install','tsc','-p',f'tsconfig.{name}-test.json'],timeout=180)
                suite('marker-'+name,front+['node','-e',f"require('node:fs').writeFileSync('{build}/package.json', JSON.stringify({{type:'commonjs'}}))"],timeout=60)
                suite('frontend-'+name,front+['node','--test',*['tests/'+test for test in tests]],'node',180)
            suite('frontend-build',front+['npm','run','build'],timeout=300)
            if common.git('rev-parse','HEAD')!=commit or common.git('status','--porcelain'):
                raise common.ReleaseError('Source changed during hosted tests.')
        except (common.ReleaseError, subprocess.SubprocessError, OSError, ValueError, KeyError) as exc:
            print('CI FAILED:', str(exc) if isinstance(exc, common.ReleaseError) else type(exc).__name__,file=sys.stderr)
            failed=True
        finally:
            # Volume deletion is scoped to this unique, disposable hosted project only.
            try:
                run(['docker','compose','--project-name',project,'down','--volumes','--remove-orphans'],timeout=180)
            except (subprocess.SubprocessError,OSError):
                print('Disposable CI project cleanup failed.',file=sys.stderr)
                failed=True
            summary=Path(os.environ['GITHUB_STEP_SUMMARY'])
            with summary.open('a',encoding='utf-8') as stream:
                stream.write(f'## Phase 13 CI: {"FAIL" if failed else "PASS"}\n\nCommit: `{commit}`\n\n')
                stream.write('Private approved historical-import module excluded; local release regression remains mandatory.\n\n')
                stream.write('| Suite | Test executions |\n|---|---:|\n')
                for row in rows: stream.write(f"| {row['suite']} | {row['tests'] if row['tests'] is not None else 'check'} |\n")
                stream.write(f"\nTotal test executions: {sum(row['tests'] or 0 for row in rows)}\n")
    return int(failed)


if __name__=='__main__':
    try:
        sys.exit(main())
    except common.ReleaseError as exc:
        sys.exit(str(exc))
