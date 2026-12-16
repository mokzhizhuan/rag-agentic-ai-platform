/** Retrieval Lab request/response contracts. The backend remains authoritative. */
export const profiles = ['standard', 'advanced', 'deep'] as const;
export type RetrievalProfile = typeof profiles[number];
export const profileLabels: Record<RetrievalProfile, string> = {
    standard: 'Standard', advanced: 'Advanced', deep: 'Deep',
};
export const metadataFields = [
    {key:'format', label:'File format', values:['pdf','docx','txt','md','csv','xlsx']},
    {key:'filename', label:'Exact filename', limit:255},
    {key:'page_min', label:'Page from', numeric:true},
    {key:'page_max', label:'Page to', numeric:true},
    {key:'worksheet', label:'Worksheet', limit:100},
    {key:'row_min', label:'Row from', numeric:true},
    {key:'row_max', label:'Row to', numeric:true},
    {key:'section', label:'Document section', limit:500},
    {key:'chunking_strategy', label:'Chunking strategy', values:['standard','semantic','hierarchical']},
    {key:'ingestion_engine', label:'Ingestion framework', values:['custom','langchain','llamaindex']},
] as const;
export type FilterKey = typeof metadataFields[number]['key'];
export type FilterDraft = Partial<Record<FilterKey, string>>;
export type ComparisonInput = {
    question: string; profiles: RetrievalProfile[]; document_ids: number[] | null;
    filters: FilterDraft; top_k: number; adaptive: boolean; score_gap: number;
    max_chars: number; answer: string;
};
export type ComparisonRequest = Omit<ComparisonInput, 'filters'> & {
    metadata_filters: Partial<Record<FilterKey, string | number>>;
};
export type Evidence = {
    chunk_id: number; document_id: number; filename: string; page: number | null;
    chunk_index: number; text: string; score: number; citation_id: number | null;
    source: Record<string, string | number>; source_spans: {start:number;end:number}[];
};
export type ProfileResult = {
    profile: RetrievalProfile; planned_queries: string[]; retrieval_ms: number;
    candidate_count: number | null; raw_candidate_count: number | null;
    selected_count: number; retained_count: number; original_chars: number; context_chars: number;
    omitted_count: number; score_kind: 'cosine_similarity' | 'relative_rerank';
    adaptive_selection: {complexity:string; reason:string; target_k:number; selected_k:number} | null;
    query_diagnostics: {query_index:number; semantic_count:number; keyword_count:number; candidate_count:number}[];
    evidence: Evidence[]; generation_required: boolean | null; abstention: string | null;
    lexical_sufficient?: boolean | null;
    grounding: {status:string; invalid_citations:number[]; claim_count?:number; literal_match_count?:number; citation_coverage?:number} | null;
};
export type ComparisonResponse = {
    version:'retrieval-comparison-v1'; question:string; provider:'ollama'; embedding_model:string;
    framework:'custom'; execution:'sequential'; generation_performed:false;
    settings: Omit<ComparisonRequest,'question'|'answer'>; results:ProfileResult[];
};

export function buildComparisonRequest(input: ComparisonInput): ComparisonRequest {
    const question = input.question.trim();
    if (Array.from(question).length < 2 || Array.from(question).length > 1000) throw new Error('Question must contain 2–1000 characters.');
    if (!input.profiles.length || new Set(input.profiles).size !== input.profiles.length || input.profiles.some(p=>!profiles.includes(p))) throw new Error('Select distinct retrieval profiles.');
    if (input.document_ids !== null && (!input.document_ids.length || input.document_ids.length > 100 || input.document_ids.some(n=>!Number.isSafeInteger(n)||n<1) || new Set(input.document_ids).size!==input.document_ids.length)) throw new Error('Select a valid document scope.');
    if (!Number.isInteger(input.top_k) || input.top_k<2 || input.top_k>8) throw new Error('Top-K must be between 2 and 8.');
    if (!Number.isInteger(input.max_chars)||input.max_chars<1||input.max_chars>12000) throw new Error('Context budget must be between 1 and 12,000 characters.');
    if (typeof input.adaptive!=='boolean'||!Number.isFinite(input.score_gap)||input.score_gap<.01||input.score_gap>1) throw new Error('Invalid adaptive configuration.');
    if (Array.from(input.answer).length>16000) throw new Error('Optional answer is too long.');
    const metadata_filters: ComparisonRequest['metadata_filters'] = {};
    if (Object.keys(input.filters).some(key=>!metadataFields.some(f=>f.key===key))) throw new Error('Unknown metadata filter.');
    for (const field of metadataFields) {
        const value = input.filters[field.key]?.trim();
        if (!value) continue;
        if ('numeric' in field) {
            const n=Number(value);
            if (!/^\d+$/.test(value)||!Number.isSafeInteger(n)||n<1||n>2147483647) throw new Error(`Invalid ${field.label}.`);
            metadata_filters[field.key]=n;
        } else if ('values' in field) {
            if (!(field.values as readonly string[]).includes(value)) throw new Error(`Invalid ${field.label}.`);
            metadata_filters[field.key]=value;
        } else {
            if (Array.from(value).length>field.limit||value.includes('\0')) throw new Error(`Invalid ${field.label}.`);
            metadata_filters[field.key]=value;
        }
    }
    for (const [low, high] of [['page_min','page_max'],['row_min','row_max']] as const) {
        if (Number(metadata_filters[low]??1)>Number(metadata_filters[high]??2147483647)) throw new Error('Range start cannot exceed range end.');
    }
    const {filters: _filters, ...rest}=input;
    return {...rest, question, answer:input.answer.trim(), profiles:[...input.profiles], document_ids:input.document_ids===null?null:[...input.document_ids], metadata_filters};
}

export function effectiveChunking(engine:string, strategy:'standard'|'semantic'|'hierarchical') {
    return engine==='custom'?strategy:'standard';
}

export function parseComparisonResponse(value:unknown, expected:ComparisonRequest): ComparisonResponse {
    // Reject an incompatible or incomplete response, never substitute illustrative metrics.
    const record=(v:unknown): v is Record<string,unknown> => !!v && typeof v==='object' && !Array.isArray(v);
    const count=(v:unknown):v is number => typeof v==='number' && Number.isSafeInteger(v) && v>=0;
    const finite=(v:unknown):v is number => typeof v==='number' && Number.isFinite(v);
    const fail=():never=>{throw new Error('Invalid retrieval comparison response.');};
    if (!record(value)||value.version!=='retrieval-comparison-v1'||value.question!==expected.question||value.provider!=='ollama'||typeof value.embedding_model!=='string'||value.framework!=='custom'||value.execution!=='sequential'||value.generation_performed!==false||!record(value.settings)||!Array.isArray(value.results)||value.results.length!==expected.profiles.length) return fail();
    const settings=value.settings;
    const sameList=(a:unknown,b:readonly unknown[]|null)=>b===null?a===null:Array.isArray(a)&&a.length===b.length&&a.every((x,i)=>x===b[i]);
    if (!sameList(settings.profiles,expected.profiles)||!sameList(settings.document_ids,expected.document_ids)||settings.top_k!==expected.top_k||settings.max_chars!==expected.max_chars||settings.adaptive!==expected.adaptive||settings.score_gap!==expected.score_gap||!record(settings.metadata_filters)) return fail();
    const returnedFilters=settings.metadata_filters;
    if(Object.keys(returnedFilters).length!==Object.keys(expected.metadata_filters).length||Object.entries(expected.metadata_filters).some(([k,v])=>returnedFilters[k]!==v)) return fail();
    for (const [i,r] of value.results.entries()) {
        if (!record(r)||r.profile!==expected.profiles[i]||!Array.isArray(r.planned_queries)||r.planned_queries.length<1||r.planned_queries.length>3||r.planned_queries.some(q=>typeof q!=='string')||!finite(r.retrieval_ms)||r.retrieval_ms<0) return fail();
        for (const key of ['selected_count','retained_count','original_chars','context_chars','omitted_count']) if (!count(r[key])) return fail();
        if (!count(r.selected_count)||!count(r.retained_count)||!count(r.omitted_count)||r.selected_count>expected.top_k||r.retained_count+r.omitted_count!==r.selected_count||!Array.isArray(r.evidence)||r.evidence.length!==r.retained_count) return fail();
        for(const key of ['candidate_count','raw_candidate_count']) if(r[key]!==null&&!count(r[key])) return fail();
        if (r.score_kind!==(r.profile==='standard'?'cosine_similarity':'relative_rerank')) return fail();
        if (r.profile!=='standard'&&(!count(r.context_chars)||r.context_chars>expected.max_chars)) return fail();
        const chunkIds = new Set<number>();
        for (const [index,e] of r.evidence.entries()) {
            if (!record(e)||!count(e.chunk_id)||!count(e.document_id)||!count(e.chunk_index)||typeof e.filename!=='string'||typeof e.text!=='string'||!finite(e.score)||!(e.page===null||count(e.page))||!(e.citation_id===null||count(e.citation_id))||!record(e.source)||Object.values(e.source).some(v=>typeof v!=='string'&&!finite(v))||!Array.isArray(e.source_spans)||e.source_spans.some(span=>!record(span)||!count(span.start)||!count(span.end)||span.end<=span.start)) return fail();
            if(e.chunk_id<1||e.document_id<1||chunkIds.has(e.chunk_id)) return fail();
            chunkIds.add(e.chunk_id);
            if(r.profile==='standard'?e.citation_id!==null:e.citation_id!==index+1) return fail();
        }
        if (!Array.isArray(r.query_diagnostics)||r.query_diagnostics.some(d=>!record(d)||!count(d.query_index)||!count(d.semantic_count)||!count(d.keyword_count)||!count(d.candidate_count))||!(r.adaptive_selection===null||record(r.adaptive_selection))||!(r.grounding===null||record(r.grounding))||!(r.abstention===null||typeof r.abstention==='string')||!(r.generation_required===null||typeof r.generation_required==='boolean')) return fail();
        if (r.lexical_sufficient !== undefined && (r.profile === 'standard' ? r.lexical_sufficient !== null : typeof r.lexical_sufficient !== 'boolean')) return fail();
        if(record(r.adaptive_selection)&&(typeof r.adaptive_selection.complexity!=='string'||typeof r.adaptive_selection.reason!=='string'||!count(r.adaptive_selection.target_k)||!count(r.adaptive_selection.selected_k))) return fail();
        if(record(r.grounding)&&(typeof r.grounding.status!=='string'||!Array.isArray(r.grounding.invalid_citations)||r.grounding.invalid_citations.some(x=>!count(x)))) return fail();
    }
    return value as unknown as ComparisonResponse;
}
