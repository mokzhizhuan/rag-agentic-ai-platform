/** Closed agent error messages; arbitrary backend bodies are never echoed. */
const agentDetails: Record<string, string> = {
    'Invalid request.': 'Invalid agent request. Check the objective and remove sensitive information.',
    'Invalid advanced agent objective.': 'Invalid agent request. Check the objective and remove sensitive information.',
    'Agent access denied.': 'Agent access denied.',
    'Invalid approval policy.': 'Invalid approval policy.',
    'Invalid mode.': 'Invalid execution mode.',
    'Invalid decision.': 'Invalid approval decision.',
    'Idempotency conflict.': 'Request conflicts with an existing run. Refresh runs before retrying.',
    'Active run cannot be deleted.': 'Cancel or finish the active run before deleting it.',
    'Agent queue full.': 'Agent queue full. Finish or cancel an outstanding run.',
    'Advanced agent does not accept attachments.': 'Advanced Agent does not accept attachments.',
    'Advanced agent requires LangGraph and local Ollama.': 'Advanced Agent requires LangGraph and local Ollama.',
    'Unsupported advanced agent request fields.': 'Unsupported Advanced Agent request fields.',
    'Question must contain 2–1500 characters': 'Question must contain 2–1500 characters.',
};
export function agentHttpError(status: number, body: unknown): string {
    const detail = body && typeof body === 'object' && 'detail' in body ? body.detail : undefined;
    const fallback: Record<number, string> = {
        400: 'Invalid agent request. Check the objective and remove sensitive information.',
        401: 'Authentication required. Sign in again.',
        403: 'Agent access denied. Check your session and permissions.',
        404: 'Run or conversation not found. Refresh your history.',
        409: 'Agent state has changed. Refresh before retrying.',
        429: 'Agent queue or request limit reached. Try again after outstanding work finishes.',
    };
    const message = typeof detail === 'string' && Object.prototype.hasOwnProperty.call(agentDetails,detail)
        ? agentDetails[detail] : fallback[status] ?? 'Agent request failed. Check service availability.';
    return `${status}: ${message}`;
}

/** Reject impossible selections instead of silently changing execution routes. */
export function chatSelectionError(engine: string, mode: string, files: number): string | null {
    if (!['custom','langchain','langgraph','llamaindex','langflow','haystack'].includes(engine) || !['auto','rag','agent','advanced'].includes(mode)) return 'Unsupported chat selection.';
    if (mode === 'advanced' && (engine !== 'langgraph' || files > 0)) return 'Advanced Agent requires LangGraph and no attachments.';
    if (engine === 'langflow' && (mode !== 'rag' || files > 0)) return 'Langflow requires Standard RAG and indexed Knowledge Base documents only.';
    return null;
}

export function retrievalProfileError(profile: string, engine: string, mode: string, provider: string, files: number): string | null {
    if (!['standard','advanced','deep','research'].includes(profile)) return 'Unsupported retrieval profile.';
    if (profile !== 'standard' && (mode !== 'rag' || !['custom','langchain','llamaindex'].includes(engine) || provider !== 'ollama' || files > 0)) return 'Advanced retrieval requires RAG mode, local Ollama, a supported framework and no attachments.';
    return null;
}

/** Invalidate pending polling responses before a user mutation or selection. */
export class PollRevision {
    private version = 0;
    capture(): number { return this.version; }
    invalidate(): void { this.version++; }
    isCurrent(value: number): boolean { return value === this.version; }
}

export function fixtureActions(id: string): string {
    switch(id) {
        case 'manual-reject': return 'Select Reject and stop at the first calculator approval. Do not approve.';
        case 'refinement-reject': return 'Approve the first knowledge search. When the second approval appears, select Reject and stop.';
        case 'manual-approve': case 'atlas-manual': return 'Approve each exact requested operation until completion.';
        case 'missing-evidence': return 'Let both automatic searches finish; do not add a document for this fictional project.';
        default: return 'Let the automatic run finish.';
    }
}

/** Partial historical and approval events may only carry a model count.
 * Never invent zero counters or show undefined values. */
type AgentCounters = {
    task_count?: unknown; iteration_count?: unknown; tool_call_count?: unknown;
    model_call_count?: unknown; retrieval_round?: unknown; retrieval_requested?: unknown;
    retrieval_covered?: unknown; retrieval_conflicts?: unknown;
};
function count(value: unknown): value is number {
    return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0;
}
export function agentCounterText(event: AgentCounters, mode: 'single' | 'multi' = 'single'): string {
    const parts: string[] = [];
    const multi = mode === 'multi';
    const progress = multi ? event.task_count : event.iteration_count;
    if (count(progress)) parts.push(`${multi ? 'Tasks' : 'Iterations'} ${progress}/${multi ? 4 : 5}`);
    if (count(event.tool_call_count)) parts.push(`Tools ${event.tool_call_count}/5`);
    if (count(event.model_call_count)) parts.push(`Models ${event.model_call_count}/${multi ? 10 : 6}`);
    return parts.join(' · ');
}
export function agentRetrievalText(event: AgentCounters): string {
    const parts: string[] = [];
    if (count(event.retrieval_round)) parts.push(`Retrieval round ${event.retrieval_round}/2`);
    if (count(event.retrieval_covered) && count(event.retrieval_requested)) {
        parts.push(`Coverage ${event.retrieval_covered}/${event.retrieval_requested}`);
    }
    if (count(event.retrieval_conflicts)) parts.push(`Conflicts ${event.retrieval_conflicts}`);
    return parts.join(' · ');
}

export type WorkspaceTab = 'chat' | 'documents' | 'create' | 'diagnostics' | 'benchmarks' | 'observability' | 'evaluation' | 'retrieval' | 'workflows' | 'integration';
export const workspaceTabs: readonly WorkspaceTab[] = ['chat','documents','create','diagnostics','benchmarks','observability','evaluation','retrieval','workflows','integration'];
export type WorkspaceMessage = { error: string; notice: string };
export type WorkspaceMessages = Partial<Record<WorkspaceTab, WorkspaceMessage>>;
const emptyMessage: WorkspaceMessage = {error:'',notice:''};
export function messagesForTab(messages: WorkspaceMessages, tab: WorkspaceTab): WorkspaceMessage {
    return messages[tab] ?? emptyMessage;
}
export function updateWorkspaceMessage(messages: WorkspaceMessages, tab: WorkspaceTab,
    field: keyof WorkspaceMessage, value: string | ((previous: string) => string)): WorkspaceMessages {
    const previous = messagesForTab(messages, tab);
    const next = typeof value === 'function' ? value(previous[field]) : value;
    return next === previous[field] ? messages : {...messages, [tab]: {...previous, [field]: next}};
}

/** Only trust a bounded integer delta-seconds Retry-After value. No auto retry. */
export function quotaHttpError(retryAfter: string | null): string {
    const base = '429: Request or workload limit reached.';
    if (retryAfter !== null && /^[0-9]{1,5}$/.test(retryAfter)) {
        const seconds = Number(retryAfter);
        if (Number.isSafeInteger(seconds) && seconds >= 1 && seconds <= 86400) {
            return `${base} Try again in ${seconds} seconds.`;
        }
    }
    return `${base} Finish outstanding work or free storage before trying again.`;
}

const toolErrors: Record<string,string> = {
    tool_not_allowed: 'You are not allowed to use this tool.',
    request_id_used: 'This request was already sent. Refresh the list.',
    approver_not_allowed: 'Someone else must approve this request.',
    already_decided: 'This request was already decided.',
    request_expired: 'This request expired. Create a new one.',
    request_changed: 'This request changed after it was shown. Nothing was done.',
    nothing_to_check: 'There is nothing to check yet. Try again in a minute.',
};
export function toolHttpError(status: number, body: unknown): string {
    const code = body && typeof body === 'object' && 'code' in body ? body.code : undefined;
    if (typeof code === 'string' && Object.hasOwn(toolErrors, code)) return toolErrors[code];
    return status === 400 ? 'Check the text. Passwords and keys are not accepted.' : 'The tool request failed. Refresh and try again.';
}
