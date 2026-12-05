
import { useState } from 'react';

import type { Api } from '../services/api';
import type { BenchmarkComparison, BenchmarkEngine, BenchmarkOrder } from '../types';


export function useBenchmarkActions(api: Api) {

    const [question, setQuestion] = useState(
        'What is the difference between LangChain and LangGraph?'
    );

    const [engines, setEngines] =
        useState<BenchmarkEngine[]>([
            'custom',
            'langchain',
            'langgraph',
            'llamaindex',
        ]);
    const [order, setOrder] = useState<BenchmarkOrder>('normal');

    const [running, setRunning] = useState(false);

    const [error, setError] = useState('');

    const [comparison, setComparison] =
        useState<BenchmarkComparison | null>(null);


    async function runComparison() {

        const text = question.trim();

        const length = Array.from(text).length;

        if (running || engines.length < 2 || engines.length > 5 ||
            new Set(engines).size !== engines.length || length < 2 || length > 1000) {
            return;
        }

        setRunning(true);
        setError('');
        setComparison(null);

        try {

            const result = await api(
                '/api/benchmarks/compare/',
                {
                    method: 'POST',

                    headers: {
                        'Content-Type': 'application/json',
                    },

                    body: JSON.stringify({
                        question: text,
                        provider: 'ollama',
                        engines,
                        order,
                    }),
                }
            );

            setComparison(result);

        } catch (err) {

            setError(
                err instanceof Error
                    ? err.message
                    : 'Benchmark failed.'
            );

        } finally {

            setRunning(false);

        }
    }


    return {
        question,
        setQuestion,
        engines,
        setEngines,
        order,
        setOrder,
        running,
        error,
        comparison,
        runComparison,
    };
}
