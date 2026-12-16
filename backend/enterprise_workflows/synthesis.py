"""Bounded generation using only caller-authorized evidence excerpts."""

import os
from contextlib import closing
from dataclasses import dataclass, field
from typing import TypedDict

from ai_frameworks.langgraph_agent.security import safe_text
from ai_frameworks.capabilities import ENGINES
from knowledge.grounding import (
    ABSTENTION,
    build_grounded_prompt,
    validate_grounded_answer,
)
from knowledge.chat_grounding import (
    checked_answer,
    evidence_sufficient,
    fallback_excerpts,
)

MAX_EVIDENCE = 8
MAX_CONTEXT = 9600
MAX_ANSWER = 4000


@dataclass(frozen=True)
class SynthesisResult:

    engine: str
    model: str
    answer: str = field(repr=False)
    grounding_status: str
    generation_performed: bool
    provider: str = 'ollama'


def configuration(engine):

    from ai_frameworks.evaluation.quality_capture import configuration as local_config

    if type(engine) is not str or engine not in ENGINES:
        raise ValueError('Unsupported synthesis engine.')

    if engine == 'langflow':
        raise ValueError('Enterprise Langflow synthesis is not enabled.')

    config = local_config([engine], False)

    safe_text(config['generation_model'], 120, multiline=False)
    safe_text(config['embedding_model'], 120, multiline=False)

    return config


def bounded_evidence(evidence):

    if type(evidence) is not list or len(evidence) > MAX_EVIDENCE:
        raise ValueError('Invalid synthesis evidence.')

    result = []
    total = 0

    for i, row in enumerate(evidence, 1):

        if type(row) is not dict:
            raise ValueError('Invalid evidence record.')

        if type(row.get('citation_id')) is not int or row['citation_id'] != i:
            raise ValueError('Invalid citation order.')

        excerpts = row.get('excerpts')

        if type(excerpts) is not list or not 1 <= len(excerpts) <= 120:
            raise ValueError('Invalid evidence excerpts.')

        parts = []

        for excerpt in excerpts:

            safe_text(excerpt, 1200)

            total += len(excerpt)
            parts.append(excerpt)

        if len('\n'.join(parts)) > 1200:
            raise ValueError('Evidence passage exceeds limit.')

        result.append({
            'citation_id': i,
            'excerpts': parts,
        })

    if total > MAX_CONTEXT:
        raise ValueError('Evidence context exceeds limit.')

    return result


def native_tokens(engine, question, prompt):

    from ai_frameworks.engine import stream_with_engine
    from chat.prompt_security import split_grounded_prompt

    policy, payload = split_grounded_prompt(prompt)

    yield from stream_with_engine(
        payload,
        [],
        [],
        provider_override='ollama',
        system_override=policy,
        memory_context='',
        engine=engine,
    )


class GraphState(TypedDict):

    answer: str


def graph_tokens(question, prompt):

    from langgraph.graph import StateGraph, START, END
    from langsmith import tracing_context

    # Fixed graph: one generation node, no routing or tool registry.
    # No checkpointer, retrieval, memory or additional model calls.

    def generate_node(state):

        with closing(native_tokens('custom', question, prompt)) as tokens:

            parts = []
            size = 0

            for token in tokens:

                if type(token) is not str:
                    raise ValueError('Invalid generation token.')

                size += len(token)

                if size > 16000:
                    raise ValueError('Generation exceeds limit.')

                parts.append(token)

        return {'answer': ''.join(parts)}

    graph = StateGraph(GraphState)

    graph.add_node('approved_synthesis', generate_node)
    graph.add_edge(START, 'approved_synthesis')
    graph.add_edge('approved_synthesis', END)

    with tracing_context(enabled=False):

        result = graph.compile().invoke(
            {'answer': ''},
            config={'recursion_limit': 4},
        )

    yield result['answer']


def generation_tokens(engine, question, prompt):

    if engine == 'langgraph':
        yield from graph_tokens(question, prompt)

    elif engine in ('custom', 'langchain', 'llamaindex'):
        yield from native_tokens(engine, question, prompt)

    else:
        raise ValueError('Unsupported synthesis engine.')


def synthesize(engine, question, evidence):

    question = safe_text(question, 1000, minimum=2)

    before = configuration(engine)
    registry = bounded_evidence(evidence)

    model = before['generation_model']

    if not evidence_sufficient(question, registry):

        return SynthesisResult(
            engine=engine,
            model=model,
            answer=ABSTENTION,
            grounding_status='insufficient_evidence',
            generation_performed=False,
        )

    prompt = build_grounded_prompt(question, registry)

    from langsmith import tracing_context

    with tracing_context(enabled=False):

        with closing(
            generation_tokens(engine, question, prompt)
        ) as tokens:

            answer, status = checked_answer(tokens, registry)

    if configuration(engine) != before:
        raise ValueError('Synthesis configuration changed.')

    if status == 'literal_match':

        grounding = 'literal_match'

        if len(answer) > MAX_ANSWER:
            answer = fallback_excerpts(question, registry)

            grounding = (
                'fallback_abstained'
                if answer == ABSTENTION
                else 'extractive_fallback'
            )

    else:

        answer = fallback_excerpts(question, registry)

        grounding = (
            'fallback_abstained'
            if answer == ABSTENTION
            else 'extractive_fallback'
        )

    answer = safe_text(answer, MAX_ANSWER)

    expected = (
        'abstained'
        if answer == ABSTENTION
        else 'literal_match'
    )

    if validate_grounded_answer(answer, registry)['status'] != expected:
        raise ValueError('Invalid synthesis output.')

    return SynthesisResult(
        engine=engine,
        model=model,
        answer=answer,
        grounding_status=grounding,
        generation_performed=True,
    )
