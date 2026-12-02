import type { BenchmarkEngine, BenchmarkOrder } from '../../types';

export const engineLabels: Record<BenchmarkEngine, string> = {
    custom: 'Custom Python',
    langchain: 'LangChain',
    langgraph: 'LangGraph',
    llamaindex: 'LlamaIndex',
};

const available: BenchmarkEngine[] = [
    'custom',
    'langchain',
    'langgraph',
    'llamaindex',
];

type Props = {
    engines: BenchmarkEngine[];
    setEngines: (engines: BenchmarkEngine[]) => void;
    order: BenchmarkOrder;
    setOrder: (order: BenchmarkOrder) => void;
    running: boolean;
};

export function BenchmarkFrameworkSelector({ engines, setEngines, order, setOrder, running }: Props) {
    return <div className="benchmark-selection">
        <strong>Frameworks to compare</strong>
        <div className="benchmark-options">
            {available.map(engine => <label className="benchmark-checkbox" key={engine}>
                <input type="checkbox" checked={engines.includes(engine)} disabled={running}
                    onChange={e => setEngines(e.target.checked ? [...engines, engine] : engines.filter(x => x !== engine))} />
                {engineLabels[engine]}
            </label>)}
        </div>
        {engines.length < 2 && <p className="muted">Select at least two frameworks.</p>}
        <label className="benchmark-label">Execution order</label>
        <select value={order} disabled={running} onChange={e => setOrder(e.target.value as BenchmarkOrder)}>
            <option value="normal">Default order</option>
            <option value="reverse">Reverse order</option>
            <option value="random">Randomized order</option>
        </select>
        <p className="muted">Frameworks execute sequentially. Actual order is shown with the results.</p>
    </div>;
}
