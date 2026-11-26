
import { useState } from 'react';

import type { Api } from '../services/api';
import type { BenchmarkComparison } from '../types';


export function useBenchmarkActions(api: Api) {

    const [question, setQuestion] = useState(
        'What is the difference between LangChain and LangGraph?'
    );

    const [reverseOrder, setReverseOrder] = useState(false);

    const [running, setRunning] = useState(false);

    const [error, setError] = useState('');

    const [comparison, setComparison] =
        useState<BenchmarkComparison | null>(null);


    async function runComparison() {

        const text = question.trim();

        if (running || text.length < 2 || text.length > 1000) {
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
                        reverse_order: reverseOrder,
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
        reverseOrder,
        setReverseOrder,
        running,
        error,
        comparison,
        runComparison,
    };
}
