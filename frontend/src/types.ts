export type Doc = {
    id: number;
    filename: string;
    status: string;
    error: string;
    byte_size: number;
    chunk_count: number;
    embedding_model: string;
    ingestion_engine?: IngestionEngine;
};
export type IngestionEngine =
    'custom' | 'langchain';
export type Source = {
    document_id: number;
    filename: string;
    page: number | null;
    chunk_index: number;
    similarity: number;
    excerpt: string;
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
export type BenchmarkEngine = AIEngine;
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
    'custom' | 'langchain' | 'langgraph';

export type GraphRoute =
    'knowledge_search' | 'calculator' | 'general';

export type GraphNodeName =
    'initialize' |
    'router' |
    'knowledge_search' |
    'calculator' |
    'general' |
    'generate';

export type GraphNodeEvent = {
    node: GraphNodeName;
    status: 'completed';
};

export type GraphExecution = {
    route: GraphRoute | null;
    nodes: GraphNodeEvent[];
    error: string;
};