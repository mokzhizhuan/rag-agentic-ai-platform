import { ragText } from './../../ragLanguage';
import type { AdvancedGraphNodeName, AdvancedGraphNodeEvent, GraphExecution } from '../../types';
import '../../langgraph.css';
const labels: Record<AdvancedGraphNodeName, string> = {
    advanced_initialize: 'Initialize authorized state',
    advanced_plan: 'Plan / check remaining budget',
    advanced_tool: 'Dispatch and settle tool',
    advanced_observe: 'Observe and recheck authorization',
    advanced_finalize: 'Finalize response',
};
export function AdvancedWorkflowPanel({execution, running}: {execution: GraphExecution; running: boolean}) {
    const events = execution.nodes.filter((event): event is AdvancedGraphNodeEvent => 'iteration_count' in event);
    const latest = events[events.length - 1];
    return <section className="agent-workflow-panel">
        <div className="agent-workflow-heading"><strong>{ragText("Advanced Agent Workflow")}</strong><small>{running ? ragText("Executing...") : execution.error ? ragText("Ended with error") : latest ? ragText("Latest execution") : ragText("Awaiting request")}</small></div>
        <p className="muted">{ragText("Request-local state. No durable checkpoints. Repeated node visits show the actual execution loop.")}</p>
        {latest && <p>{ragText("Iterations:")} {latest.iteration_count}{ragText("/5 · Tools:")} {latest.tool_call_count}{ragText("/5 · Models:")} {latest.model_call_count}/6</p>}
        <div className="agent-workflow-nodes">
            {events.map((event, i) => <div className="agent-workflow-node completed" key={`${event.node}-${i}`}><span className="agent-node-indicator">{i + 1}</span><span>{labels[event.node]}{event.tool ? ` · ${event.tool}` : ''}{event.tool_transport === 'mcp' ? ragText(" · MCP") : ''}</span><small>{event.tool_error_code || event.tool_status || 'Settled'}</small></div>)}
        </div>
        {execution.error && <p className="agent-workflow-error" role="alert">{execution.error}</p>}
    </section>;
}
