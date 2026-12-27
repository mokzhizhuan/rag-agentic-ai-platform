from core.quotas import limit_inflight
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from time import perf_counter
from ai_frameworks.observability.recorder import record
from ai_frameworks.observability.stream_outcome import observe_stream
from core.access import still_allowed
from django.db import transaction
from django.utils.timezone import now
from rest_framework.renderers import BaseRenderer, JSONRenderer

class EventStreamRenderer(BaseRenderer):
    media_type = 'text/event-stream'
    format = 'event-stream'
    charset = 'utf-8'
    def render(self, data, accepted_media_type=None, renderer_context=None):
        # Successful requests return StreamingHttpResponse and bypass this
        # renderer. DRF validation/authentication failures must be JSON, not
        # an iterable of dictionary keys masquerading as an SSE response.
        if renderer_context and renderer_context.get('response') is not None:
            renderer_context['response']['Content-Type'] = 'application/json'
        return JSONRenderer().render(data, accepted_media_type, renderer_context)
from ai_frameworks.langgraph_agent.streaming import stream_graph_events
from ai_frameworks.langgraph_agent.persistence.checkpoints import (
    locked_thread, delete_checkpoints, inspect_checkpoints, ThreadBusy,
)
from ai_frameworks.engine import (
    stream_with_engine,
    SUPPORTED_ENGINES,
)
from ai_frameworks.langchain_rag import (
    retrieve_passages as langchain_retrieve_passages,
)
from ai_frameworks.llamaindex_rag import (
    retrieve_passages as llamaindex_retrieve_passages,
    LlamaIndexRAGError,
)
from django.shortcuts import get_object_or_404
from pgvector.django import CosineDistance
from rest_framework.decorators import api_view, permission_classes, renderer_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from connectors.access import enforce
from knowledge import answer_access
from knowledge.models import KnowledgeChunk, KnowledgeDocument
from knowledge.embeddings import embed,config
from knowledge.standard_search import search as standard_search
from .conversation_titles import conversation_title
from .models import Conversation,ChatMessage,UserMemory,ConversationSummary,MemoryPreference
from .providers import generate,chat_settings,ChatProviderError
from config.secret_manager import is_openai_configured
from config.text_providers import HOSTED_TEXT_PROVIDERS, TEXT_PROVIDERS, hosted_text_key

def serialize_conversation(c):
    return {'id':c.pk,'title':c.title,'created_at':c.created_at.isoformat(),'updated_at':c.updated_at.isoformat()}
def serialize_message(m):
    return {'id':m.pk,'role':m.role,'content':m.content,'sources':m.sources,'model':m.model,'created_at':m.created_at.isoformat()}

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def conversations(request):
    items=Conversation.objects.filter(owner_sub=request.user.sub).order_by('-updated_at')[:100]
    return Response({'conversations':[serialize_conversation(c) for c in items]})

@api_view(['GET','DELETE'])
@permission_classes([IsAuthenticated])
def conversation_detail(request,pk):
    c=get_object_or_404(Conversation,pk=pk,owner_sub=request.user.sub)
    if request.method=='DELETE':
        try:
            with locked_thread(request.user.sub, pk) as thread_id:
                c=get_object_or_404(Conversation,pk=pk,owner_sub=request.user.sub)
                delete_checkpoints(thread_id)
                c.delete()
        except ThreadBusy as exc:
            return Response({'detail':str(exc)},status=409)
        return Response(status=204)
    return Response({'conversation':serialize_conversation(c),'messages':[serialize_message(m) for m in answer_access.messages(request.user.sub,c.messages.order_by('-id')[:200])[::-1]]})

@api_view(['GET', 'DELETE'])
@permission_classes([IsAuthenticated])
def graph_checkpoints(request, pk):
    owner_sub = request.user.sub
    get_object_or_404(Conversation, pk=pk, owner_sub=owner_sub)
    try:
        with locked_thread(owner_sub, pk) as thread_id:
            get_object_or_404(Conversation, pk=pk, owner_sub=owner_sub)
            if request.method == 'DELETE':
                delete_checkpoints(thread_id)
                return Response(status=204)
            return Response(inspect_checkpoints(thread_id))
    except ThreadBusy as exc:
        return Response({'detail': str(exc)}, status=409)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@limit_inflight('chat', 'CHAT_ACTIVE', 'CHAT_GLOBAL_ACTIVE')
def ask(request):
    if request.data.get('retrieval_profile', 'standard') != 'standard':
        return Response({'detail': 'Advanced retrieval requires the streaming chat endpoint.'}, status=400)
    question=request.data.get('question','')
    if not isinstance(question,str) or not (2 <= len(question.strip()) <= 1500):
        return Response({'detail':'Question must contain 2–1500 characters'},status=400)
    question=question.strip()
    cid=request.data.get('conversation_id')
    if cid is not None and (isinstance(cid,bool) or not isinstance(cid,int)):
        return Response({'detail':'conversation_id must be an integer'},status=400)
    c=None
    if cid is not None:
        c=get_object_or_404(Conversation,pk=cid,owner_sub=request.user.sub)
    try:
        ep,em=config()
        cp,cm=chat_settings()
        enforce(request.user.sub)
        base=KnowledgeChunk.objects.filter(document__owner_sub=request.user.sub,
            document__status='ready',document__embedding_provider=ep,document__embedding_model=em)
        if not base.exists():
            return Response({'detail':'No indexed documents for the configured embedding model. Upload a document before chatting.'},status=400)
        vector=embed([question])[0]
        chunks=list(base.select_related('document').annotate(distance=CosineDistance('embedding',vector)).order_by('distance','pk')[:4])
        threshold=float(__import__('os').getenv('RAG_MIN_SIMILARITY','0.15'))
        passages=[]
        for ch in chunks:
            similarity=1-float(ch.distance)
            if similarity < threshold:continue
            passages.append({'document_id':ch.document_id,'filename':ch.document.filename,
                'page':ch.page,'chunk_index':ch.index,'text':ch.text,'similarity':round(similarity,4)})
        history=answer_access.messages(request.user.sub,c.messages.order_by('-id')[:6])[::-1] if c else []
        if not passages:
            answer='I could not find enough information in your uploaded documents to answer that.'
            model='retrieval-only';sources=[]
        else:
            answer,_,model=generate(question,passages,history)
            sources=[{**{k:p[k] for k in ('document_id','filename','page','chunk_index','similarity')},'excerpt':p['text'][:700]} for p in passages]
    except ChatProviderError as exc:
        return Response({'detail':str(exc)},status=503)
    except Exception as exc:
        # Embedding errors are DRF exceptions with a safe structured detail.
        from rest_framework.exceptions import APIException
        if isinstance(exc,APIException):
            return Response({'detail':exc.detail},status=503)
        raise
    # Save only after successful generation, avoiding empty turns on model failure.
    with transaction.atomic():
        if c is None:
            c=Conversation.objects.create(owner_sub=request.user.sub,title=conversation_title(question))
        user_msg=ChatMessage.objects.create(conversation=c,role='user',content=question)
        assistant_msg=ChatMessage.objects.create(conversation=c,role='assistant',content=answer,sources=sources,model=model)
        c.save(update_fields=['updated_at'])
    return Response({'conversation':serialize_conversation(c),'user_message':serialize_message(user_msg),'assistant_message':serialize_message(assistant_msg)})


# Restricted arithmetic parser: no names, calls, attributes or arbitrary evaluation.
import ast
import operator
import re
_CALC = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul,
         ast.Div:operator.truediv, ast.Mod:operator.mod, ast.Pow:operator.pow}
def safe_calculate(expression):
    expression = expression.strip()
    if len(expression) > 80:
        raise ValueError('Expression too long')
    def visit(node, depth=0):
        if depth > 12: raise ValueError('Expression too complex')
        if isinstance(node, ast.Expression): return visit(node.body, depth+1)
        if isinstance(node, ast.Constant) and type(node.value) in (int,float):
            if abs(node.value)>1e9: raise ValueError('Number too large')
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            val=visit(node.operand,depth+1)
            return -val if isinstance(node.op,ast.USub) else val
        if isinstance(node, ast.BinOp) and type(node.op) in _CALC:
            a=visit(node.left,depth+1);b=visit(node.right,depth+1)
            if isinstance(node.op,ast.Pow) and abs(b)>8: raise ValueError('Exponent too large')
            result=_CALC[type(node.op)](a,b)
            if abs(result)>1e12: raise ValueError('Result too large')
            return result
        raise ValueError('Only arithmetic expressions are allowed')
    return visit(ast.parse(expression,mode='eval'))


def standalone_calculation(question):
    match = re.fullmatch(
        r'(?:\b(?:calculate|compute|what is|evaluate)\s*:?\s+)?([0-9.()+*/% \t-]{1,80}?)[?.]?',
        question.strip(), re.IGNORECASE,
    )
    if match and re.search(r'[0-9]', match[1]) and re.search(r'[+*/%-]', match[1]):
        return match[1]
    return None

# Streamed alternative to ask() — original endpoint retained for compatibility.
import json
import logging
import os
from django.http import StreamingHttpResponse
from .document_names import names_document
from .providers import stream_generate, plan_tool, plan_auto, rewrite_followup, GENERAL_PROMPT
from .web_research import should_search, research, context as web_context, WebResearchError
# Phase 5: bounded, in-memory attachment extraction. Original binaries are not retained.
from .attachments import AttachmentError
from .attachments import extract_chat_files
from .memory import conversation_context, update_summary, memory_system_context, auto_remember, rejected


stream_log = logging.getLogger(__name__)


# Resolve short document follow-ups only within the currently selected conversation.
# Never use history from another conversation or another account.
def _contextual_document_question(question, conversation, *, before_message_id=None):
    """Return a source-backed earlier user/assistant pair for an ambiguous follow-up.

    The caller has already scoped conversation to the authenticated owner.
    Do not look across conversations or use source excerpts as instructions.
    """
    import re
    if conversation is None:
        return None
    reference = re.search(
        r"\b(that|this|the|same|it|its|their|those)\s+"
        r"(project|document|file|report|record|one|system|company|policy|"
        r"study|device|product|process|procedure|equipment|contract|person)\b|"
        r"\b(its|their|his|her)\s+\w+\b|\b(it|they|them)\b",
        question, re.I,
    )
    if not reference:
        return None
    messages = conversation.messages.order_by('-id')
    if before_message_id is not None:
        messages = messages.filter(pk__lt=before_message_id)
    recent = answer_access.messages(conversation.owner_sub, messages[:20])
    grounded_idx = next(
        (i for i, m in enumerate(recent)
         if m.role == 'assistant' and bool(m.sources)), None
    )
    if grounded_idx is None:
        return None
    previous = next((m.content for m in recent[grounded_idx + 1:]
                     if m.role == 'user'), '')
    if not previous:
        return None
    return previous, recent[grounded_idx].content

ACCESS_ENDED = {'code': 'access_revoked', 'detail': 'Your access was ended. Sign in again.'}


def _sse(event, payload):
    return f'event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n'

@api_view(['POST'])
@renderer_classes([EventStreamRenderer, JSONRenderer])
@permission_classes([IsAuthenticated])
@limit_inflight('chat', 'CHAT_ACTIVE', 'CHAT_GLOBAL_ACTIVE')
def ask_stream(request):
    if not isinstance(request.data, Mapping):
        return Response({'detail': 'Invalid request body.'}, status=400)
    question = request.data.get('question', '')
    owner_sub = request.user.sub
    incoming = request.FILES.getlist('files')
    if request.data.get('mode') == 'advanced' and incoming:
        return Response({'detail': 'Advanced agent does not accept attachments.'}, status=400)
    try:
        chat_files = extract_chat_files(incoming)
    except AttachmentError as exc:
        return Response({'detail': str(exc)}, status=400)
    if not isinstance(question, str) or not (2 <= len(question.strip()) <= 1500):
        return Response({'detail': 'Question must contain 2–1500 characters'}, status=400)
    question = question.strip()
    mode = request.data.get('mode', 'rag')
    if mode not in ('rag', 'agent', 'auto', 'advanced'):
        return Response(
            {'detail': 'Unsupported chat mode'},
            status=400
        )
    # AI provider selection
    selected_provider = request.data.get(
        'provider',
        'ollama'
    )
    if selected_provider not in TEXT_PROVIDERS:
        return Response(
            {'detail': 'Unsupported AI provider'},
            status=400
        )
    # Docker Secrets validation
    if selected_provider == 'openai' and not is_openai_configured():
        return Response(
            {'detail': 'OpenAI is not configured on the backend'},
            status=400
        )
    # Phase 10.1 - AI framework selection
    selected_engine = request.data.get(
        'engine',
        'custom'
    )
    if selected_engine not in SUPPORTED_ENGINES:
        return Response(
            {'detail': 'Unsupported AI framework'},
            status=400
        )
    if selected_provider in HOSTED_TEXT_PROVIDERS:
        if selected_engine not in ('custom', 'haystack') or mode == 'advanced':
            return Response({'detail': 'This provider requires Custom Python or Haystack chat.'}, status=400)
        if not hosted_text_key(selected_provider):
            label = HOSTED_TEXT_PROVIDERS[selected_provider].label
            return Response({'detail': f'{label} is not configured on the backend'}, status=400)
    from knowledge.chat_grounding import validate_chat_profile
    retrieval_profile = request.data.get('retrieval_profile', 'standard')
    try:
        validate_chat_profile(retrieval_profile, mode, selected_engine, selected_provider, bool(incoming), question)
        if retrieval_profile != 'standard' and set(request.data) - {'question', 'provider', 'mode', 'engine', 'conversation_id', 'retrieval_profile', 'edit_message_id', 'memory'}:
            raise ValueError('Unsupported advanced retrieval request fields.')
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    if mode == 'advanced':
        from ai_frameworks.langgraph_agent.security import safe_text, safe_owner
        try: safe_owner(owner_sub)
        except ValueError: return Response({'detail':'Agent access denied.'},status=403)
        try: safe_text(request.data.get('question'),1500,minimum=2)
        except ValueError: return Response({'detail':'Invalid advanced agent objective.'},status=400)
        if selected_engine != 'langgraph' or selected_provider != 'ollama':
            return Response({'detail': 'Advanced agent requires LangGraph and local Ollama.'}, status=400)
        if set(request.data) - {'question', 'provider', 'mode', 'engine', 'conversation_id', 'edit_message_id', 'memory'}:
            return Response({'detail': 'Unsupported advanced agent request fields.'}, status=400)
    # Phase 10.8 - LlamaIndex currently supports
    # local Ollama generation only.
    if (
        selected_engine == 'llamaindex'
        and selected_provider != 'ollama'
    ):
        return Response(
            {
                'detail':
                    'LlamaIndex currently supports Ollama only.'
            },
            status=400
        )
    use_memory = request.data.get('memory', 'on')
    if use_memory not in ('on', 'off'):
        return Response({'detail': 'memory must be on or off'}, status=400)
    cid = request.data.get('conversation_id')
    if isinstance(cid, str) and cid.isdecimal():
        cid = int(cid)
    if cid in ('', None):
        cid = None
    if cid is not None and (isinstance(cid, bool) or not isinstance(cid, int)):
        return Response({'detail': 'conversation_id must be an integer'}, status=400)
    owner_sub = request.user.sub  # Evaluate authentication BEFORE leaving DRF wrapper.
    conversation_id = None
    if cid is not None:
        conversation_id = get_object_or_404(Conversation, pk=cid, owner_sub=owner_sub).pk
    edit_id = request.data.get('edit_message_id')
    if 'edit_message_id' in request.data:
        if isinstance(edit_id, str) and len(edit_id) <= 19 and edit_id.isdecimal():
            edit_id = int(edit_id)
        if conversation_id is None or type(edit_id) is not int or not 1 <= edit_id < 2**63:
            return Response({'detail': 'A valid conversation and user message are required to edit.'}, status=400)
        get_object_or_404(ChatMessage, pk=edit_id, conversation_id=conversation_id, role='user')
    principal = request.user  # Capture trusted authenticated principal before lazy streaming.
    # Do not use request inside the lazy generator; it runs after the view returns.
    telemetry = {}
    graph_nodes = []
    saved_exchange = False

    def execute_events(c, thread_id=None, *, edited_turn=None):
        nonlocal saved_exchange
        answer = ''
        try:
            stream_log.info(
                "AI engine=%s provider=%s mode=%s",
                selected_engine,
                selected_provider,
                mode,
            )
            arithmetic = None
            if not chat_files and mode in ('auto', 'agent') and retrieval_profile == 'standard' and selected_engine != 'langgraph':
                arithmetic = standalone_calculation(question)
            prior_grounded = None
            if arithmetic is None and not chat_files and mode != 'advanced' and retrieval_profile == 'standard':
                prior_grounded = _contextual_document_question(question, c, before_message_id=edit_id)
            document_followup = prior_grounded is not None
            enforce(owner_sub)
            # Do not leave it to a small model to notice that a question names a document.
            named_document = (
                mode == 'auto' and arithmetic is None and not chat_files and not document_followup
                and names_document(question, KnowledgeDocument.objects.filter(
                    owner_sub=owner_sub, status='ready').values_list('filename', flat=True))
            )
            resolved_question = question
            if document_followup and mode in ('auto', 'rag'):
                yield _sse('status', {'stage': 'resolving', 'message': 'Resolving document follow-up...'} )
                resolved_question = rewrite_followup(question, *prior_grounded, selected_provider)
            if arithmetic is not None:
                telemetry['route'] = 'calculator'
                try:
                    result = safe_calculate(arithmetic)
                    if not isinstance(result, (int, float)):
                        raise ValueError('Unsupported calculation result')
                except (ValueError, SyntaxError, ArithmeticError):
                    yield _sse('error', {'code': 'invalid_calculation', 'detail': 'Unable to calculate this expression.'})
                    return
                answer = f'{result:g}' if isinstance(result, float) else str(result)
                sources, model = [], 'calculator'
                yield _sse('tool', {'name': 'calculator', 'status': 'completed'})
                yield _sse('token', {'text': answer})
            elif retrieval_profile == 'research':
                from contextlib import closing
                from knowledge import research_chat
                from knowledge.retrieval import RetrievalError
                telemetry['route'] = 'knowledge_search'
                try:
                    # Closing the browser connection stops the run at the next step.
                    with closing(research_chat.stream(question, owner_sub)) as progress:
                        for kind, value in progress:
                            if kind == 'status':
                                yield _sse('status', {'stage': 'research', 'message': value})
                except (RetrievalError, ValueError):
                    yield _sse('error', {'code': 'provider_unavailable', 'detail': 'Research failed. Check local embedding configuration and service availability.'})
                    return
                if not still_allowed(request.user, 'chat', 'knowledge.read'):
                    yield _sse('error', ACCESS_ENDED)
                    return
                telemetry['retrieved_chunks'] = value['retrieved']
                answer, sources = value['answer'], value['sources']
                model = {'answered': 'research (checked against sources)', 'conflict': 'research (sources disagree)',
                         'excerpt': 'retrieved excerpts (not a verified answer)'}.get(value['status'], 'retrieval-only')
                yield _sse('sources', {'sources': sources})
                yield _sse('token', {'text': answer})
            elif retrieval_profile != 'standard':
                from contextlib import closing
                from knowledge.chat_grounding import prepare_chat, evidence_sufficient, checked_answer, chat_sources, fallback_excerpts
                from knowledge.grounding import ABSTENTION
                from knowledge.retrieval import RetrievalError
                telemetry['route'] = 'knowledge_search'
                yield _sse('status', {'stage': 'searching', 'message': 'Retrieving grounded evidence...'})
                try:
                    result = prepare_chat(question, owner_sub, retrieval_profile)
                except RetrievalError:
                    yield _sse('error', {'detail': 'Advanced retrieval failed. Check local embedding configuration and service availability.'})
                    return
                registry = result['citation_registry']
                telemetry['retrieved_chunks'] = len(registry)
                sources = []
                answer, model = ABSTENTION, 'retrieval-only'
                grounding_status = 'insufficient_coverage' if registry else 'no_evidence'
                if evidence_sufficient(question, registry):
                    yield _sse('status', {'stage': 'generating', 'message': 'Generating and validating answer before publication...'})
                    system, payload = result['grounded_prompt'].split('\n', 1)
                    with closing(stream_with_engine(payload, [], [], provider_override=selected_provider,
                            system_override=system, engine=selected_engine)) as tokens:
                        answer, grounding_status = checked_answer(tokens, registry)
                    if grounding_status == 'literal_match':
                        _, model = chat_settings(selected_provider)
                        sources = chat_sources(result, retrieval_profile)
                    else:
                        # Rejected model output is never published or persisted.
                        # Display a labeled extractive evidence preview instead,
                        # only if the top citation covers all requested terms.
                        fallback = fallback_excerpts(question, registry)
                        if fallback != ABSTENTION:
                            answer = fallback
                            model = 'retrieved excerpts (not a verified answer)'
                            sources = [source for source in chat_sources(result, retrieval_profile)
                                       if source['citation_id'] == registry[0]['citation_id']]
                            yield _sse('status', {'stage': 'generating', 'message': 'Showing source excerpts; generated answer was not verified.'})
                stream_log.info('Grounded chat profile=%s validation=%s excerpt_fallback=%s evidence_count=%d',
                                retrieval_profile, grounding_status, model.startswith('retrieved excerpts'), len(registry))
                yield _sse('sources', {'sources': sources})
                yield _sse('token', {'text': answer})
            elif mode == 'advanced':
                from contextlib import closing
                from ai_frameworks.langgraph_agent.advanced.api_adapter import execute_advanced, progress_payload, result_metadata
                from ai_frameworks.langgraph_agent.advanced.admission import AdvancedBusy
                from ai_frameworks.langgraph_agent.advanced.owner_context import OwnerAccessDenied
                telemetry['route'] = 'advanced'
                yield _sse('status', {'stage': 'graph', 'message': 'Executing advanced agent...'})
                state = None
                try:
                    with closing(execute_advanced(principal, question, c.pk if c else None)) as run:
                        for event in run:
                            if event['type'] == 'progress':
                                payload = progress_payload(event)
                                graph_nodes.append(payload['node'])
                                telemetry.update(agent_iterations=payload['iteration_count'], agent_tool_calls=payload['tool_call_count'], agent_model_calls=payload['model_call_count'])
                                yield _sse('graph_node', payload)
                                yield _sse('status', {'stage': 'graph', 'message': f"Advanced agent: {payload['node'].removeprefix('advanced_')} · {payload['iteration_count']} iterations · {payload['tool_call_count']} tools"})
                                if 'tool' in payload:
                                    yield _sse('tool', {'name': payload['tool'], 'status': payload['tool_status']})
                            elif event['type'] == 'result':
                                state = event['state']
                except (AdvancedBusy, OwnerAccessDenied) as exc:
                    yield _sse('error', {'detail': str(exc)})
                    return
                if state is None:
                    yield _sse('error', {'detail': 'Advanced agent did not finish.'})
                    return
                telemetry.update(result_metadata(state))
                if state['status'] != 'completed':
                    yield _sse('error', {'detail': 'Advanced agent cancelled.' if state['status'] == 'cancelled' else 'Advanced agent failed: ' + state['error_code']})
                    return
                from ai_frameworks.langgraph_agent.security import publication_guard
                try:
                    publication_guard(state['retrieved_evidence'],owner_sub,state['final_answer'])
                    if c is not None and not Conversation.objects.filter(pk=c.pk,owner_sub=owner_sub).exists():
                        raise ValueError('Conversation unavailable.')
                except Exception:
                    yield _sse('error', {'detail':'Advanced agent result failed security validation.'})
                    return
                sources = [{**{k:p[k] for k in ('document_id','filename','page','chunk_index','similarity')}, 'excerpt':p['text'][:700]} for p in state['retrieved_evidence']]
                answer = state['final_answer']
                _, model = chat_settings(selected_provider)
                yield _sse('sources', {'sources': sources})
                yield _sse('token', {'text': answer})
            elif selected_engine == 'langgraph':
                history, conversation_summary = conversation_context(c, before_message_id=edit_id)
                if chat_files or (document_followup and mode in ('auto', 'rag')):
                    history = []
                if chat_files:
                    conversation_summary = ''
                used_memories = []
                extra_context = memory_system_context(owner_sub, question, conversation_summary,
                                                      use_personal=(mode != 'rag' and not chat_files and use_memory == 'on'),
                                                      conversation_id=c and c.pk, used=used_memories)
                if used_memories:
                    yield _sse('memory_used', {'memories': [_memory(m) for m in used_memories]})
                attachment_passages = [dict(document_id=0, filename=f['filename'], page=None,
                    chunk_index=i, text=f['text'], similarity=1.0, attachment=True,
                    saved_file_id=f.get('saved_file_id')) for i, f in enumerate(chat_files)]
                graph_question = resolved_question if document_followup and mode in ('auto', 'rag') else question
                if not 2 <= len(graph_question.strip()) <= 1500:
                    graph_question = question
                sources, answer, route = [], '', None
                _, model = chat_settings(selected_provider)
                yield _sse('status', {'stage': 'graph', 'message': 'Executing LangGraph...'})
                for event in stream_graph_events(graph_question, owner_sub, selected_provider, mode,
                        history=history, memory_context=extra_context, attachment_passages=attachment_passages,
                        force_knowledge=named_document or (document_followup and mode in ('auto', 'rag')),
                        thread_id=None if edited_turn else thread_id):
                    kind, payload = event['type'], event['payload']
                    if kind == 'graph_node':
                        graph_nodes.append(payload.get('node'))
                    if kind == 'graph_tool_error':
                        telemetry['tool_failed'] = True
                    if kind == 'graph_sources':
                        telemetry['retrieved_chunks'] = len(payload['sources'])
                        sources = [{**{k: p[k] for k in ('document_id', 'filename', 'page', 'chunk_index', 'similarity')},
                            'excerpt': p['text'][:700], 'attachment': bool(p.get('attachment')),
                            'saved_file_id': p.get('saved_file_id')} for p in payload['sources']]
                        yield _sse('sources', {'sources': sources})
                    elif kind == 'graph_route':
                        route = payload['route']
                        telemetry['route'] = route
                        yield _sse(kind, payload)
                        yield _sse('tool', {'name': route, 'status': 'selected'})
                    elif kind == 'graph_answer':
                        answer = payload['answer'].strip()
                    else:
                        yield _sse(kind, payload)
                if not answer:
                    yield _sse('error', {'detail': 'AI provider returned an empty answer'})
                    return
                if route == 'calculator':
                    model = 'calculator'
                elif route == 'knowledge_search' and not sources:
                    model = 'retrieval-only'
            else:
                chosen_tool = 'knowledge_search' if chat_files else 'general'
                if mode == 'auto':
                    yield _sse('status', {'stage': 'routing', 'message': 'Choosing the best answer source...'})
                    chosen_tool = 'attachment_search' if chat_files else ('knowledge_search' if document_followup or named_document else plan_auto(question, selected_provider))
                    yield _sse('tool', {'name':chosen_tool, 'status':'selected'})
                elif mode == 'rag':
                    # Standard RAG must search indexed documents, not default to general.
                    chosen_tool = 'knowledge_search' if not chat_files else 'attachment_search'
                    yield _sse('status', {'stage': 'searching', 'message': 'Searching knowledge base...'})
                if mode == 'agent':
                    yield _sse('status', {'stage':'planning','message':'Selecting an agent tool...'})
                    chosen_tool = 'attachment_search' if chat_files else plan_tool(question, selected_provider)
                    yield _sse('tool', {'name':chosen_tool,'status':'started'})
                web_results=[]
                if mode == 'agent' and not chat_files and should_search(question, chosen_tool):
                    yield _sse('status', {'stage':'web_search','message':'Researching public sources...'} )
                    try:
                        web_results=research(question)
                        yield _sse('tool', {'name':'web_search','status':'completed','result_count':len(web_results)})
                        yield _sse('web_sources', {'sources':web_results})
                        chosen_tool='web_search'
                    except WebResearchError as exc:
                        yield _sse('status', {'stage':'web_search','message':str(exc)+' Continuing without web results.'})
                        if chosen_tool=='web_search':chosen_tool='general'
                calc_result = None
                provider, model = chat_settings(selected_provider)
                passages = [dict(document_id=0, filename=f['filename'], page=None,
                                 chunk_index=i, text=f['text'], similarity=1.0,
                                 attachment=True, saved_file_id=f.get('saved_file_id')) for i, f in enumerate(chat_files)]
                if chat_files:
                    yield _sse('status', {'stage':'attachments', 'message':f'Reading {len(chat_files)} attached file(s)...'})
                if mode == 'agent' and chosen_tool == 'calculator':
                    import re
                    expression = re.sub(r'^\s*(calculate|compute|what is|evaluate)\s*:?\s*', '', question, flags=re.I).rstrip(' ?.')
                    try:
                        calc_result = safe_calculate(expression)
                    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError) as exc:
                        yield _sse('error', {'detail':'Calculator accepts arithmetic expressions only (example: Calculate 12 * 7).'})
                        return
                elif chosen_tool == 'knowledge_search' and not chat_files:
                    yield _sse('status', {'stage': 'searching', 'message': 'Searching knowledge base...'})
                    ep, em = config()
                    provider, model = chat_settings(selected_provider)
                    if (
                        selected_engine == 'llamaindex'
                        and ep != 'ollama'
                    ):
                        yield _sse('error', {
                            'detail':
                                'LlamaIndex knowledge retrieval requires '
                                'Ollama embeddings.'
                        })
                        return
                    base = KnowledgeChunk.objects.filter(
                        document__owner_sub=owner_sub, document__status='ready',
                        document__embedding_provider=ep, document__embedding_model=em,
                    )
                    if not base.exists():
                        if mode == 'auto':
                            chosen_tool = 'general'
                            yield _sse('status', {'stage': 'routing', 'message': 'No indexed documents; using general AI knowledge.'})
                        else:
                            yield _sse('error', {'detail': 'No indexed documents for the configured embedding model. Upload a document first.'})
                            return
                
                    if chosen_tool == 'knowledge_search':

                        if selected_engine == 'langchain':

                            yield _sse('status', {
                                'stage': 'searching',
                                'message':
                                    'Searching with LangChain...'
                            })

                            passages = langchain_retrieve_passages(
                                resolved_question,
                                owner_sub
                            )
                        elif selected_engine == 'llamaindex':

                            yield _sse('status', {
                                'stage': 'searching',
                                'message':
                                    'Searching with LlamaIndex...'
                            })

                            passages = llamaindex_retrieve_passages(
                                resolved_question,
                                owner_sub
                            )
                        else:

                            passages = standard_search(
                                resolved_question,
                                owner_sub,
                                embedder=embed,
                                top_k=int(os.getenv('RAG_TOP_K', '2')),
                                min_similarity=float(os.getenv('RAG_MIN_SIMILARITY', '0.15')),
                            )
                if mode == 'auto' and chosen_tool == 'knowledge_search' and not passages:
                    chosen_tool = 'general'
                    yield _sse('status', {'stage':'routing','message':'No relevant passages; answering from general AI knowledge.'})
                telemetry['route'] = chosen_tool
                telemetry['retrieved_chunks'] = len(passages)
                if mode == 'agent':
                    yield _sse('tool', {'name':chosen_tool,'status':'completed'})
                sources = [{**{k: p[k] for k in ('document_id', 'filename', 'page', 'chunk_index', 'similarity')},
                            'excerpt': p['text'][:700], 'attachment': bool(p.get('attachment')), 'saved_file_id': p.get('saved_file_id')} for p in passages]
                yield _sse('sources', {'sources': sources})
                # A newly attached file is the authoritative input for this request.
                # Old turns may refer to different filenames and must not contaminate analysis.
                history, conversation_summary = conversation_context(c, before_message_id=edit_id)
                # The current attachment is authoritative: don't mix preceding file discussions.
                if chat_files:
                    history, conversation_summary = [], ''
                used_memories = []
                extra_context = memory_system_context(owner_sub, question, conversation_summary,
                                                      use_personal=(mode != 'rag' and not chat_files and use_memory == 'on'),
                                                      conversation_id=c and c.pk, used=used_memories)
                if used_memories:
                    yield _sse('memory_used', {'memories': [_memory(m) for m in used_memories]})
                if web_results:
                    extra_context += '\n' + web_context(web_results)
                answer = ''
                if calc_result is not None:
                    answer = f'{calc_result:g}' if isinstance(calc_result, float) else str(calc_result)
                    model = 'calculator'
                    yield _sse('token', {'text':answer})
                elif passages:
                    yield _sse('status', {'stage': 'generating', 'message': 'Generating answer...'})
                    # For resolved document follow-ups, the standalone question is
                    # authoritative. Prior assistant answers must not overshadow
                    # the new requested attribute.
                    generation_question = resolved_question if document_followup and mode in ('auto', 'rag') else question
                    generation_history = [] if document_followup and mode in ('auto', 'rag') else history
                    for token in stream_with_engine(
                        generation_question,
                        passages,
                        generation_history,
                        provider_override=selected_provider,
                        memory_context=extra_context,
                        engine=selected_engine,
                    ):
                        answer += token
                        yield _sse('token', {'text': token})
                    answer = answer.strip()
                    if not answer:
                        yield _sse('error', {'detail': 'AI provider returned an empty answer'})
                        return
                elif (mode == 'auto' and chosen_tool == 'general') or (mode == 'agent' and chosen_tool in ('general','web_search')):
                    yield _sse('status', {'stage':'generating','message':'Answering using available research and model knowledge...' if web_results else 'Answering from model knowledge (no web search)...'})
                    for token in stream_with_engine(
                        question,
                        [],
                        history,
                        provider_override=selected_provider,
                        system_override=GENERAL_PROMPT,
                        memory_context=extra_context,
                        engine=selected_engine,
                    ):
                        answer += token
                        yield _sse('token', {'text': token})
                    answer = answer.strip()
                    if not answer:
                        yield _sse('error', {'detail': 'AI provider returned an empty answer'})
                        return
                else:
                    answer = 'I could not find enough information in your uploaded documents to answer that.'
                    model = 'retrieval-only'
                    yield _sse('token', {'text': answer})
                if web_results and answer.strip():
                    footer='\n\nWeb sources:\n'+'\n'.join(f'- {r["title"]}: {r["url"]}' for r in web_results)
                    answer += footer
                    yield _sse('token', {'text':footer})
            # Save only after complete generation, and only while the person still has access.
            if not still_allowed(request.user, 'chat'):
                yield _sse('error', ACCESS_ENDED)
                return
            user_content = question + (('\n\n[Attachments: ' + ', '.join(f['filename'] for f in chat_files) + ']') if chat_files else '')
            with transaction.atomic():
                if edited_turn:
                    user_msg, assistant_msg = edited_turn
                    user_msg.content = user_content
                    user_msg.save(update_fields=['content'])
                    assistant_msg.content, assistant_msg.sources, assistant_msg.model = answer, sources, model
                    assistant_msg.save(update_fields=['content', 'sources', 'model'])
                    ConversationSummary.objects.filter(conversation=c).delete()
                    if thread_id is not None:
                        delete_checkpoints(thread_id)
                else:
                    if c is None:
                        c = Conversation.objects.create(owner_sub=owner_sub, title=conversation_title(question))
                    user_msg = ChatMessage.objects.create(conversation=c, role='user', content=user_content)
                    assistant_msg = ChatMessage.objects.create(
                        conversation=c, role='assistant', content=answer, sources=sources, model=model,
                    )
                c.save(update_fields=['updated_at'])
                if mode != 'advanced':
                    update_summary(c)
            saved_exchange = True
            # Saving chat history must succeed even if memory extraction has a problem.
            try:
                added_memories = [] if mode == 'advanced' or retrieval_profile != 'standard' or use_memory == 'off' else auto_remember(owner_sub, question, has_attachments=bool(chat_files))
                if added_memories:
                    yield _sse('memory_saved', {'memories': [_memory(m) for m in added_memories]})
            except Exception:
                stream_log.exception('Auto memory extraction failed')
            yield _sse('done', {
                'conversation': serialize_conversation(c),
                'user_message': serialize_message(user_msg),
                'assistant_message': serialize_message(assistant_msg),
            })
        except GeneratorExit:
            raise
        except ChatProviderError:
            yield _sse('error', {
                # Text the reader already saw stays on screen, but it is never saved as an answer.
                'code': 'partial_answer' if answer else 'provider_unavailable',
                'detail': 'The selected AI provider could not complete the request.',
            })
        except LlamaIndexRAGError as exc:
            yield _sse('error', {
                'detail': str(exc)
            })
        except Exception:
            if mode=='advanced':
                stream_log.warning('Advanced agent execution failed.')
                yield _sse('error', {'detail':'Advanced agent execution failed.'})
            else:
                stream_log.exception('RAG stream failed')
                yield _sse('error', {'detail': 'Streaming failed on the server. Check docker compose logs --tail=100 backend for the exact exception.'})

    def events():
        new_conversation = False
        try:
            if conversation_id is None and (selected_engine != 'langgraph' or mode == 'advanced'):
                yield from execute_events(None)
                return
            elif conversation_id is None:
                c = Conversation.objects.create(owner_sub=owner_sub, title=conversation_title(question))
                new_conversation = True
                pk = c.pk
            else:
                pk = conversation_id
            with locked_thread(owner_sub, pk) as thread_id:
                c = Conversation.objects.filter(pk=pk, owner_sub=owner_sub).first()
                if c is None:
                    yield _sse('error', {'detail': 'Conversation no longer exists.'})
                    return
                edited_turn = None
                if edit_id is not None:
                    user_msg = c.messages.filter(pk=edit_id, role='user').first()
                    assistant_msg = c.messages.filter(pk__gt=edit_id).order_by('pk').first()
                    if user_msg is None or assistant_msg is None or assistant_msg.role != 'assistant':
                        yield _sse('error', {'code': 'edit_unavailable', 'detail': 'This message no longer has a reply to replace.'})
                        return
                    edited_turn = (user_msg, assistant_msg)
                try:
                    graph_thread = thread_id if selected_engine == 'langgraph' and mode != 'advanced' else None
                    yield from execute_events(c, thread_id if edited_turn else graph_thread, edited_turn=edited_turn)
                finally:
                    # Preserve existing save-on-success semantics for new graph chats.
                    # Existing conversations may retain incomplete workflow metadata.
                    if new_conversation and not saved_exchange:
                        delete_checkpoints(thread_id)
                        c.delete()
        except GeneratorExit:
            raise
        except ThreadBusy as exc:
            yield _sse('error', {'code': 'conversation_busy', 'detail': str(exc)})
        except Exception:
            if mode=='advanced':
                stream_log.warning('Advanced agent persistence failed.')
                yield _sse('error', {'detail':'Advanced agent persistence failed.'})
            else:
                stream_log.exception('Chat checkpoint lifecycle failed')
                yield _sse('error', {'detail': 'Chat persistence failed. Check backend logs.'})

    def observed_events():
        started = datetime.now(timezone.utc)
        clock = perf_counter()
        def finish(status):
            record(owner_sub, 'chat', started, clock,
                   {**telemetry, 'engine': selected_engine, 'provider': selected_provider,
                    'status': status, **({'graph_nodes': len(graph_nodes)} if selected_engine == 'langgraph' else {})}, graph_nodes)
        yield from observe_stream(events(), telemetry, finish)

    result = StreamingHttpResponse(observed_events(), content_type='text/event-stream; charset=utf-8')
    result['Cache-Control'] = 'no-cache, no-transform'
    result['X-Accel-Buffering'] = 'no'
    return result



def _memory(item):
    return {'id': item.pk, 'content': item.content, 'version': item.version, 'source': item.source,
            'conversation_id': item.conversation_id, 'expires_at': item.expires_at and item.expires_at.isoformat(),
            'created_at': item.created_at.isoformat()}


def _memory_fields(data):
    """Validated content and expiry from a create or edit request. Raises ValueError with a safe message."""
    fields = {}
    if 'content' in data:
        content = data['content']
        if not isinstance(content, str) or not 3 <= len(content.strip()) <= 1200:
            raise ValueError('Memory must be 3–1200 characters')
        reason = rejected(content)
        if reason:
            raise ValueError(reason)
        fields['content'] = content.strip()
    if 'expires_in_days' in data:
        days = data['expires_in_days']
        if days is not None and (type(days) is not int or not 1 <= days <= 3650):
            raise ValueError('Expiry must be 1–3650 days, or empty')
        fields['expires_at'] = days and now() + timedelta(days=days)
    return fields


@api_view(['GET', 'POST', 'DELETE'])
@permission_classes([IsAuthenticated])
def memories(request):
    owner_sub = request.user.sub
    if request.method == 'DELETE':
        return Response({'deleted': UserMemory.objects.filter(owner_sub=owner_sub).delete()[0]})
    if request.method == 'GET':
        # Expired notes are already unused; remove them when their owner looks.
        UserMemory.objects.filter(owner_sub=owner_sub, expires_at__lte=now()).delete()
        items = UserMemory.objects.filter(owner_sub=owner_sub)[:100]
        pref = MemoryPreference.objects.filter(owner_sub=owner_sub).first()
        return Response({'memories': [_memory(m) for m in items],
                         'mode': pref.mode if pref else 'manual'})
    mode = request.data.get('mode', None)
    if mode is not None:
        if mode not in ('manual','auto'):
            return Response({'detail': 'Memory mode must be manual or auto'}, status=400)
        MemoryPreference.objects.update_or_create(owner_sub=owner_sub, defaults={'mode': mode})
        return Response({'mode': mode})
    try:
        fields = _memory_fields({'content': '', **request.data})
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    cid = request.data.get('conversation_id')
    if cid is not None:
        if type(cid) is not int or cid < 1:
            return Response({'detail': 'conversation_id must be an integer'}, status=400)
        fields['conversation'] = get_object_or_404(Conversation, pk=cid, owner_sub=owner_sub)
    if UserMemory.objects.filter(owner_sub=owner_sub).count() >= 100:
        return Response({'detail':'Maximum 100 personal memories'},status=400)
    return Response(_memory(UserMemory.objects.create(owner_sub=owner_sub, **fields)), status=201)


@api_view(['PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def memory_detail(request,pk):
    item=get_object_or_404(UserMemory,pk=pk,owner_sub=request.user.sub)
    if request.method == 'DELETE':
        item.delete()
        return Response(status=204)
    data, version = request.data, None
    if isinstance(data, Mapping):
        version = data.get('version')
    if type(version) is not int or set(data) - {'version', 'content', 'expires_in_days'} or len(data) < 2:
        return Response({'detail': 'Send the current version and the fields to change'}, status=400)
    try:
        fields = _memory_fields(data)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=400)
    changed = UserMemory.objects.filter(pk=pk, owner_sub=request.user.sub, version=version).update(
        version=version + 1, updated_at=now(), **fields)
    if not changed:
        return Response({'detail': 'This memory was changed elsewhere. Reload and try again.'}, status=409)
    item.refresh_from_db()
    return Response(_memory(item))
