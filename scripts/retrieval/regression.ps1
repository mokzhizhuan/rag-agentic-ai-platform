param([switch]$Phase12Only, [string]$HistoricalBundle)
# Local development regression, not a release gate. Does not stage or commit.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
Set-Location $root
$backend = @('compose','exec','-T','-e','RAG_LANGSMITH_ENABLED=false','-e','RAG_LANGFUSE_ENABLED=false','-e','LANGSMITH_TRACING=false','-e','LANGCHAIN_TRACING_V2=false','-e','AI_PROVIDER=ollama','-e','EMBEDDING_PROVIDER=ollama','-e','RAG_AGENT_TOOL_TRANSPORT=native','-e','RAG_AGENT_CACHE_BACKEND=sqlite','-e','RAG_PHASE13_DJANGO_CACHE=0','-e','RAG_TASK_EXECUTION_MODE=polling','-e','RAG_AI_RESOURCES=0','-e','RAG_DB_POOL=0','-e','RAG_PHASE13_QUOTAS=0','backend','python')
$front = @('compose','exec','-T','frontend')
function Run-Suite([string]$Label,[string[]]$Command) {
    Write-Host "=== $Label ==="
    & docker @Command
    if ($LASTEXITCODE -ne 0) { throw "$Label failed; stop and inspect output." }
}
function Assert-Db {
    $result = & docker @backend manage.py shell -c 'from django.db import connection; import json; name=connection.settings_dict[''NAME'']; test=connection.creation._get_test_db_name(); c=connection.cursor(); c.execute(''SELECT 1 FROM pg_database WHERE datname=%s'',[test]); exists=bool(c.fetchone()); c.close(); print(''RELEASE_DB=''+json.dumps([name,test,exists]))'
    if ($LASTEXITCODE -ne 0) { throw 'Database preflight failed.' }
    $lines = @($result | Where-Object { $_ -like 'RELEASE_DB=*' })
    if ($lines.Count -ne 1) { throw 'Missing database preflight marker.' }
    $v = ConvertFrom-Json -InputObject ($lines[0].Substring(11))
    if ($v.Count -ne 3 -or $v[0] -ne 'ragdb' -or $v[1] -ne 'test_ragdb' -or $v[2] -isnot [bool] -or $v[2]) { throw 'Expected ragdb and absent test_ragdb. Do not delete or reuse a database automatically.' }
}
function Assert-Idle {
    $result = & docker @backend manage.py shell -c 'from chat.models import AgentRun,AgentApproval; from artifacts.jobs import GenerationJob; from knowledge.models import KnowledgeDocument; import json; print(''RELEASE_IDLE=''+json.dumps([AgentRun.objects.filter(status__in=[''queued'',''running'',''awaiting_approval'']).count(),AgentApproval.objects.filter(status__in=[''pending'',''approved'']).count(),GenerationJob.objects.filter(status__in=[''queued'',''running'']).count(),KnowledgeDocument.objects.filter(status=''processing'').count()]))'
    if ($LASTEXITCODE -ne 0) { throw 'Idle preflight failed.' }
    $lines = @($result | Where-Object { $_ -like 'RELEASE_IDLE=*' })
    if ($lines.Count -ne 1) { throw 'Missing idle preflight marker.' }
    $v = ConvertFrom-Json -InputObject ($lines[0].Substring(13))
    if ($v.Count -ne 4 -or @($v | Where-Object { $_ -ne 0 }).Count -ne 0) { throw 'Active jobs, runs, approvals or ingestion remain. Finish them before testing.' }
}
function Run-Django([string]$Label,[string[]]$Modules) {
    Assert-Db; Assert-Idle
    Run-Suite $Label ($backend + @('manage.py','test') + $Modules + @('--verbosity','1'))
    Assert-Db
}
function Run-Frontend([string]$Name,[string]$Build,[string[]]$Tests) {
    Run-Suite "compile-$Name" ($front + @('npx','--no-install','tsc','-p',"tsconfig.$Name-test.json"))
    $marker = "require('node:fs').writeFileSync('$Build/package.json', JSON.stringify({type:'commonjs'}))"
    Run-Suite "marker-$Name" ($front + @('node','-e',$marker))
    Run-Suite "frontend-$Name" ($front + @('node','--test') + $Tests)
}
function Prepare-HistoricalFixture {
    $target = '/tmp/phase10-9-7E-8I-integrated-bundle-v2.json'
    if ($HistoricalBundle) {
        $source = Get-Item -LiteralPath $HistoricalBundle
        if ($source.PSIsContainer) { throw 'HistoricalBundle must be a file.' }
        Run-Suite 'historical-fixture-copy' @('compose','cp',$source.FullName,"backend:$target")
    } else {
        & docker compose exec -T backend test -f $target
        if ($LASTEXITCODE -ne 0) {
            $source = Join-Path $env:USERPROFILE 'Downloads/RAG-Platform-Backups/private-evaluation-fixtures/phase10-9-7E-8I-integrated-bundle-v2.json'
            if (-not (Test-Path -LiteralPath $source -PathType Leaf)) { throw 'Approved historical fixture missing. Supply -HistoricalBundle with its private local path.' }
            Run-Suite 'historical-fixture-copy' @('compose','cp',$source,"backend:$target")
        }
    }
    Run-Suite 'historical-fixture-fingerprint' ($backend + @('manage.py','shell','--no-imports','-c','import json; from pathlib import Path; from ai_frameworks.evaluation.management.commands.import_evaluation import APPROVED_V2_SHA256,fingerprint; p=Path(''/tmp/phase10-9-7E-8I-integrated-bundle-v2.json''); b=json.loads(p.read_text(encoding=''utf-8-sig'')); raise SystemExit(0 if fingerprint(b)==APPROVED_V2_SHA256 else 1)'))
}
Run-Suite 'compose-config' @('compose','config','--quiet')
Assert-Db; Assert-Idle
if (-not $Phase12Only) { Prepare-HistoricalFixture }
Run-Django 'phase12-retrieval-chat' @('knowledge.chat_grounding_test','chat.grounded_chat_integration_test','knowledge.retrieval_metrics_test','knowledge.retrieval_benchmark_integration_test','knowledge.comparison_test','knowledge.comparison_integration_test','knowledge.grounding_test','knowledge.grounding_integration_test','knowledge.adaptive_top_k_test','knowledge.adaptive_top_k_integration_test','knowledge.metadata_filters_test','knowledge.metadata_filters_integration_test','knowledge.structured_ingestion_test','knowledge.structured_ingestion_integration_test','knowledge.advanced_chunking_test','knowledge.advanced_chunking_integration_test','knowledge.compression_test','knowledge.compression_integration_test','knowledge.multi_query_test','knowledge.multi_query_integration_test','knowledge.query_processing_test','knowledge.reranking_test','knowledge.rank_fusion_test','knowledge.hybrid_test','knowledge.retrieval_test','knowledge.document_scope_test')
if (-not $Phase12Only) {
    Run-Suite 'agent-integration-security' ($backend + @('-m','unittest') + @('core.integration_test','ai_frameworks.langgraph_agent.performance_test','ai_frameworks.langgraph_agent.redis_cache_test','ai_frameworks.observability.agent_metrics_test','ai_frameworks.observability.compatibility_test','ai_frameworks.langgraph_agent.security_test','ai_frameworks.langgraph_agent.multi.retrieval_test','ai_frameworks.langgraph_agent.multi.engine_test','ai_frameworks.langgraph_agent.multi.graph_test','chat.approval_policy_test','ai_frameworks.langgraph_agent.mcp_local.protocol_test'))
    Run-Suite 'advanced-agent' ($backend + @('-m','unittest') + @('ai_frameworks.langgraph_agent.advanced.state_test','ai_frameworks.langgraph_agent.advanced.lifecycle_test','ai_frameworks.langgraph_agent.advanced.limits_test','ai_frameworks.langgraph_agent.advanced.owner_context_test','ai_frameworks.langgraph_agent.advanced.cancellation_test','ai_frameworks.langgraph_agent.advanced.validation_test','ai_frameworks.langgraph_agent.advanced.combined_integration_test','ai_frameworks.langgraph_agent.advanced.engine_test','ai_frameworks.langgraph_agent.advanced.graph_test','ai_frameworks.langgraph_agent.advanced.planner_compat_test'))
    Run-Django 'durable-mcp-api' @('core.integration_api_test','ai_frameworks.observability.agent_integration_test','ai_frameworks.observability.tests','ai_frameworks.observability.benchmark_recording_test','ai_frameworks.llamaindex_observability_test','chat.approval_test','chat.multi_test','chat.durable_test','ai_frameworks.langgraph_agent.mcp_local.integration_test','ai_frameworks.langgraph_agent.advanced.api_integration_test','ai_frameworks.langgraph_agent.advanced.owner_context_integration_test')
    Run-Django 'retrieval-scope' @('knowledge.document_scope_test','knowledge.retrieval_test','ai_frameworks.langgraph_benchmark_scope_test','ai_frameworks.custom_benchmark_scope_test','ai_frameworks.langchain_benchmark_scope_test','ai_frameworks.llamaindex_benchmark_scope_test')
    Run-Django 'framework-compatibility' @('core.jwt_authentication_test','ai_frameworks.langflow.security_test','ai_frameworks.langflow.rag_security_test','ai_frameworks.langflow.rag_integration_test','ai_frameworks.langgraph_streaming_regression_test','chat.attachment_regression_test','ai_frameworks.llamaindex_dispatcher_test','ai_frameworks.langflow_benchmark_dispatcher_test','ai_frameworks.langflow_benchmark_api_test','ai_frameworks.langflow.client_test','ai_frameworks.langflow.context_test','ai_frameworks.langflow.rag_client_test','ai_frameworks.langflow.rag_test','ai_frameworks.langflow_benchmark_test','ai_frameworks.langflow_evaluation_test','ai_frameworks.langflow_preflight_test','ai_frameworks.llamaindex_benchmark_test','ai_frameworks.llamaindex_engine_test','ai_frameworks.llamaindex_evaluation_test','ai_frameworks.llamaindex_rag_test','ai_frameworks.llamaindex_splitter_test')
    Run-Django 'generation-worker' @('artifacts.worker_regression_test','artifacts.worker_cancellation_test','artifacts.worker_concurrency_test','core.background_tasks_test')
    Run-Django 'phase13-quotas' @('core.quotas_test')
    Run-Django 'phase13-database' @('core.database_test')
    Run-Suite 'phase13-ai-resources' ($backend + @('-m','unittest','core.ai_resources_test'))
    Run-Suite 'phase13-operational-log' ($backend + @('-m','unittest','core.operational_log_test'))
    Run-Django 'phase13-operations' @('core.operational_test')
    Run-Django 'historical-evaluation' @('ai_frameworks.evaluation.tests','ai_frameworks.evaluation.scoped_import_test','ai_frameworks.evaluation.scoped_capture_test','ai_frameworks.evaluation.scoped_aggregator_test','ai_frameworks.evaluation.scope_metadata_test','ai_frameworks.evaluation.quality_grouping_test','ai_frameworks.evaluation.dataset_scope_test','ai_frameworks.evaluation.application_evaluator_integrated_test','ai_frameworks.evaluation.extraction_pipeline_test','ai_frameworks.evaluation.evaluator_metadata_test','ai_frameworks.evaluation.import_evaluation_contract_test','ai_frameworks.evaluation.import_evaluation_v2_test')
}
Run-Suite 'django-check' ($backend + @('manage.py','check'))
Run-Suite 'migration-check' ($backend + @('manage.py','makemigrations','--check','--dry-run'))
Run-Frontend 'integration' '.integration-test-build' @('tests/systemIntegration.test.cjs')
Run-Frontend 'evaluation' '.evaluation-test-build' @('tests/evaluationScope.test.cjs','tests/evaluationVersion.test.cjs')
Run-Frontend 'chat-stream' '.chat-stream-test-build' @('tests/chatStream.test.cjs','tests/advancedChatStream.test.cjs','tests/mcpChatStream.test.cjs')
Run-Frontend 'chat-attachment' '.chat-attachment-test-build' @('tests/chatAttachmentValidation.test.cjs')
Run-Frontend 'retrieval' '.retrieval-test-build' @('tests/retrievalComparison.test.cjs')
Run-Suite 'frontend-build' ($front + @('npm','run','build'))
Write-Host 'PHASE 12 DEVELOPMENT REGRESSION PASSED'
