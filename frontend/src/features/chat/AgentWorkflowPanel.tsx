
import type {
    GraphExecution,
    GraphNodeName
} from '../../types';

type Props = {
    execution: GraphExecution;
    running: boolean;
};
import '../../phase10-langgraph.css';
const nodeLabels: Record<GraphNodeName, string> = {
    initialize: 'Initialize agent state',
    router: 'Route question',
    knowledge_search: 'Retrieve knowledge',
    calculator: 'Execute calculator',
    general: 'Prepare general response',
    generate: 'Finalize response',
};

export function AgentWorkflowPanel({
    execution,
    running,
}: Props) {

    const completedNodes = new Set(
        execution.nodes.map(event => event.node)
    );

    const route = execution.route;

    const plannedNodes: GraphNodeName[] = [
        'initialize',
        'router',
    ];

    if (route) {
        plannedNodes.push(route);
    }

    plannedNodes.push('generate');

    return (
        <div className="agent-workflow-panel">

            <div className="agent-workflow-heading">
                <strong>LangGraph Agent Workflow</strong>

                <small>
                    {running ? 'Executing...' : execution.error ? 'Execution ended with error' : execution.nodes.length ? 'Latest execution' : 'Awaiting request'}
                </small>
            </div>

            <div className="agent-workflow-nodes">

                {plannedNodes.map(node => {

                    const completed = completedNodes.has(node);

                    return (
                        <div
                            className={`agent-workflow-node ${
                                completed ? 'completed' : 'pending'
                            }`}
                            key={node}
                        >
                            <span className="agent-node-indicator">
                                {completed ? '✓' : '○'}
                            </span>

                            <span>{nodeLabels[node]}</span>

                            <small>
                                {completed ? 'Completed' : !running && execution.error ? 'Not completed' : 'Pending'}
                            </small>
                        </div>
                    );
                })}

            </div>

            <div className="agent-workflow-route">
                Selected route: {route ?? 'Not selected'}
            </div>

            {execution.nodes.length > 0 && (
                <div className="agent-workflow-path">

                    {execution.nodes
                        .map(event => event.node)
                        .join(' → ')}

                </div>
            )}

            {execution.error && (
                <p className="agent-workflow-error">
                    {execution.error}
                </p>
            )}

        </div>
    );
}
