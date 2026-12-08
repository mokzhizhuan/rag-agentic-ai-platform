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
    if (!['custom','langchain','langgraph','llamaindex','langflow'].includes(engine) || !['auto','rag','agent','advanced'].includes(mode)) return 'Unsupported chat selection.';
    if (mode === 'advanced' && (engine !== 'langgraph' || files > 0)) return 'Advanced Agent requires LangGraph and no attachments.';
    if (engine === 'langflow' && (mode !== 'rag' || files > 0)) return 'Langflow requires Standard RAG and indexed Knowledge Base documents only.';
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
