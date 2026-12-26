export type Doc = {
    id: number;
    filename: string;
    status: string;
    error: string;
    byte_size: number;
    chunk_count: number;
    embedding_model: string;
    ingestion_engine?: IngestionEngine;
    chunking_strategy?: ChunkingStrategy;
    source?: {name: string; file: string} | null;
};
export type ChunkingStrategy = 'standard' | 'semantic' | 'hierarchical';
export type IngestionEngine =
    | 'custom'
    | 'langchain'
    | 'llamaindex';  
export type Source = {
    document_id: number;
    filename: string;
    page: number | null;
    chunk_index: number;
    chunk_id?: number;
    similarity: number | null;
    excerpt?: string;
    availability?: 'removed' | 'changed';
    citation_id?: number;
    rerank_score?: number;
    retrieval_profile?: 'advanced' | 'deep' | 'research';
    conflict?: boolean;
    path?: {filename: string; entity: string}[];
    source?: Record<string, string | number>;
    source_spans?: {start: number; end: number}[];
};
export type Msg = {
    id: number;
    role: 'user' | 'assistant';
    content: string;
    sources: Source[];
    model: string;
};
export type Conversation = {
    id: number;
    title: string;
    updated_at: string;
};
export type Memory = {
    id: number;
    content: string;
    version: number;
    source: 'manual' | 'auto' | 'research';
    conversation_id: number | null;
    expires_at: string | null;
};
export type CharacterProfile = {
    id: number;
    name: string;
    description: string;
    has_image: boolean;
    created_at: string;
};
export type GenerationJob = {
    id: number;
    title?: string;
    status: string;
    stage: string;
    percent: number | null;
    artifact_id: number | null;
    error: string;
    created_at: string;
    started_at: string | null;
    finished_at: string | null;
    cancel_requested: boolean;
};
export type ZipValidationFinding = {
    severity: string;
    rule: string;
    file: string;
    message: string;
};
export type ZipValidationReport = {
    summary: {
        error: number;
        warning: number;
        info: number;
    };
    files_analyzed: number;
    findings: ZipValidationFinding[];
    limitations: string[];
};
export type Artifact = {
    id: number;
    filename: string;
    format: string;
    byte_size: number;
    conversation_id: number | null;
    download_path: string;
    created_at: string;
};
export type BenchmarkEngine = AIEngine | 'langflow';
export type BenchmarkOrder = 'normal' | 'reverse' | 'random';

export type BenchmarkMetrics = {
    routing_ms?: number | null;
    graph_nodes?: number | null;
    retrieval_ms: number | null;
    first_token_ms: number | null;
    end_to_end_first_token_ms: number | null;
    generation_ms: number | null;
    total_ms: number;
    retrieved_chunks: number;
    supplied_chunks?: number;
    citation_validity_rate?: number | null;
    cited_source_coverage?: number | null;
    average_similarity: number | null;
    highest_similarity: number | null;
    answer_characters: number;
    valid_citations: number;
    invalid_citations: number;
};

export type BenchmarkResult = {
    engine: BenchmarkEngine;
    execution_path?: string[];
    provider: string;
    model: string;
    generation_performed: boolean;
    metrics: BenchmarkMetrics;
    answer: string;
    sources: Source[];
};

export type BenchmarkComparison = {
    question: string;
    provider: string;
    execution_order: BenchmarkEngine[];
    results: BenchmarkResult[];
};

export type AIEngine =
    | 'custom'
    | 'langchain'
    | 'langgraph'
    | 'llamaindex';

export type GraphRoute =
    'knowledge_search' | 'calculator' | 'general';

export type GraphNodeName =
    'initialize' |
    'router' |
    'knowledge_search' |
    'calculator' |
    'general' |
    'generate';

export type AdvancedGraphNodeName = 'advanced_initialize' | 'advanced_plan' | 'advanced_tool' | 'advanced_observe' | 'advanced_finalize';

export type AdvancedGraphNodeEvent = {
    node: AdvancedGraphNodeName;
    status: 'completed';
    iteration_count: number;
    tool_call_count: number;
    model_call_count: number;
    tool?: 'calculator' | 'knowledge_search';
    tool_status?: 'success' | 'error';
    tool_transport?: 'mcp';
    tool_error_code?: string;
};

export type GraphNodeEvent = {
    node: GraphNodeName;
    status: 'completed';
} | AdvancedGraphNodeEvent;

export type GraphExecution = {
    route: GraphRoute | null;
    nodes: GraphNodeEvent[];
    error: string;
};

export type EvaluationMetricStatus =
    | 'success'
    | 'failed'
    | 'undefined'
    | 'not_applicable';

export type EvaluationMetricName =
    | 'context_precision'
    | 'context_recall'
    | 'faithfulness'
    | 'factual_correctness'
    | 'answer_relevancy';

export type EvaluationRun = {
    id: number;
    name: string;
    schema_version: string;
    created_at: string;
    configuration: Record<string, unknown>;
    response_count: number;
    metric_count: number;
};

export type EvaluationMetricResult = {
    metric: EvaluationMetricName;
    metric_profile: string;
    judge_model: string;
    embedding_model: string | null;
    strictness: number | null;
    score: number | null;
    status: EvaluationMetricStatus;
    duration_seconds: number | null;
    execution_metadata: Record<string, unknown>;
};

export type EvaluationCitationMetrics = {
    citation_present: boolean;
    citation_count: number;
    valid_citations: number;
    invalid_citations: number;
    valid_citation_occurrences: number;
    invalid_citation_occurrences: number;
    citation_validity_rate: number | null;
    citation_indices_valid: boolean | null;
    cited_source_coverage: number | null;
};

export type EvaluationAbstentionMetrics = {
    abstention_profile?: string;
    answerable: boolean;
    response_type: string;
    generation_performed: boolean;
    false_refusal: boolean | null;
    correct_abstention: boolean | null;
    potential_unsupported_answer: boolean | null;
    abstention_decision_correct: boolean | null;
    manual_review_required: boolean;
    abstention_outcome: string;
};

export type EvaluationEngine = AIEngine | 'langflow';


export type EvaluationRetrievalScopeProfile =
    | 'legacy-unspecified-v1'
    | 'owner-wide-v1'
    | 'document-scoped-v1';

export type EvaluationDatasetDocument = {
    filename: string;
    chunk_count: number;
    content_sha256: string;
};

export type EvaluationRetrievalMetadata = {
    retrieval_scope_profile: EvaluationRetrievalScopeProfile;
    embedding_provider: string | null;
    embedding_model: string | null;
    scope_document_ids: number[] | null;
    dataset_documents: EvaluationDatasetDocument[];
    dataset_sha256: string | null;
};

export type EvaluationResponse = {
    id: number;
    case_id: string;
    engine: EvaluationEngine;
    prompt_profile: string;
    provider: string;
    generation_model: string;
    top_k: number;
    threshold: number;
    captured_at: string;
    retrieval_metadata?: EvaluationRetrievalMetadata;
    quality_profile: string;
    source_count: number;
    citation_required: boolean;

    citation_metrics: EvaluationCitationMetrics;

    abstention_metrics: EvaluationAbstentionMetrics;

    performance_metrics: Partial<BenchmarkMetrics>;

    metrics: Partial<
        Record<
            EvaluationMetricName,
            EvaluationMetricResult
        >
    >;
};

export type EvaluationOverviewData = {
    runs: EvaluationRun[];
    total_runs: number;
    limit: number;
};

export type EvaluationDetailData = {
    run: EvaluationRun;
    responses: EvaluationResponse[];
};


// ==================================================
// Phase 10.9.6 - Langflow Chat Integration
// ==================================================

// Preserve existing benchmark and evaluation engines.
export type ChatEngine = AIEngine | 'langflow' | 'haystack';

export type LangflowRagRequest = {
    question: string;
};

export type LangflowSource = Source & {
    similarity: number;
    citation: number;
};

export type LangflowCitationValidation = {
    has_citations: boolean;
    cited_indices: number[];
    valid_indices: number[];
    invalid_indices: number[];
    all_citations_valid: boolean;
};

export type LangflowMetrics = {
    retrieval_ms: number;
    generation_ms: number | null;
    total_ms: number;
    retrieved_chunks: number;
    supplied_chunks: number;
};

export type LangflowRagResponse = {
    engine: 'langflow';
    provider: 'ollama';
    mode: 'rag';
    answer: string;
    sources: LangflowSource[];
    generation_performed: boolean;
    citations: LangflowCitationValidation;
    metrics: LangflowMetrics;
};

// Temporary frontend-only result.
// Not a persisted Django conversation or message.
export type LangflowChatResult = {
    question: string;
    response: LangflowRagResponse;
};
