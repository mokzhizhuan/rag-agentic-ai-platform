"""Sequential execution controller, independent of graph and HTTP adapters."""
from copy import deepcopy
from uuid import uuid4
from .state import create_advanced_state
from .owner_context import resolve_owner_context, require_state_owner, _django_owns_conversation
from .validation import validate_state
from .lifecycle import start_run, fail_run, complete_run, request_cancel, TERMINAL
from .limits import reserve_iteration, reserve_model_call, reserve_tool_call, BudgetExceeded
from .cancellation import cancellation_checkpoint
from .registry import dispatch, normalize_output, InvalidDecision, validate_arguments
import re
from ..mcp_local.protocol import MCPError
from .planner import parse_decision, model_text
from ..security import safe_text
from ..execution_security import authorize_evidence, cancellation_requested
from .runtime_validation import validate_runtime

class Controller:
    def __init__(self, user, conversation_id=None, *, lookup=None, model=None, tool=None, cancelled=None):
        self.user=user
        self.cid=conversation_id
        self.lookup=_django_owns_conversation if lookup is None else lookup
        self.context=resolve_owner_context(user, conversation_id, owns_conversation=self.lookup)
        self.model=model_text if model is None else model
        self.cancelled=(lambda:False) if cancelled is None else cancelled
        self.tool_diagnostics={}
        self.tool=(lambda name,args,owner: dispatch(name,args,owner,cancelled=self.cancelled,diagnostics=self.tool_diagnostics)) if tool is None else tool

    def initial(self, objective, provider='ollama'):
        return create_advanced_state(objective,self.context.owner_sub,provider=provider,conversation_id=self.cid)

    def boundary(self,s):
        validate_runtime(s)
        require_state_owner(s,self.user,conversation_id=self.cid,owns_conversation=self.lookup)
        if s['owner_sub']!=self.context.owner_sub: raise ValueError('Agent access denied.')
        flag=self.cancelled()
        if type(flag) is not bool: raise ValueError('Invalid cancellation signal.')
        if flag: request_cancel(s)
        decision=cancellation_checkpoint(s,operation_in_flight=False)
        validate_state(s)
        return decision=='continue'

    def initialize(self,s):
        validate_state(s)
        require_state_owner(s,self.user,conversation_id=self.cid,owns_conversation=self.lookup)
        if s['owner_sub']!=self.context.owner_sub: raise ValueError('Agent access denied.')
        start_run(s); s['execution_path'].append('advanced_initialize')
        self.boundary(s)

    def evidence_authorized(self,s):
        try:
            authorize_evidence(s['retrieved_evidence'], self.context.owner_sub)
        except Exception:
            # Same code as the publication guard, so revocation is audited as a denial.
            fail_run(s,'retrieval_evidence_changed')
            return False
        return True

    def plan(self,s):
        if not self.boundary(s): return 'end'
        s['execution_path'].append('advanced_plan')
        # Exhausted planning budget leads to the reserved final response slot.
        if (s['iteration_count']>=s['limits']['max_iterations'] or
            s['model_call_count']>=s['limits']['max_model_calls']-1 or
            s['tool_call_count']>=s['limits']['max_tool_calls']): return 'final'
        if not self.evidence_authorized(s): return 'end'
        if not self.boundary(s): return 'end'
        reserve_iteration(s); reserve_model_call(s)
        try: raw=self.model(deepcopy(s),'planning')
        except Exception:
            fail_run(s,'provider_error'); return 'end'
        if not self.boundary(s): return 'end'
        try: decision=parse_decision(raw)
        except InvalidDecision:
            # One retry is not needed: malformed decisions terminate safely.
            fail_run(s,'invalid_state'); return 'end'
        if decision['action']=='final': return 'final'
        reserve_tool_call(s)
        s['pending_tool_call']=dict(call_id=str(uuid4()),name=decision['name'],arguments=decision['arguments'])
        validate_state(s)
        return 'tool'

    def execute(self,s):
        self.tool_diagnostics.clear()
        validate_runtime(s)
        require_state_owner(s,self.user,conversation_id=self.cid,owns_conversation=self.lookup)
        if s['owner_sub']!=self.context.owner_sub: raise ValueError('Agent access denied.')
        call=s['pending_tool_call']
        if s['status']!='running' or call is None: raise ValueError('No pending tool.')
        s['execution_path'].append('advanced_tool')
        flag=self.cancelled()
        if type(flag) is not bool: raise ValueError('Invalid cancellation signal.')
        if flag: request_cancel(s)
        status='error'; output=None
        if not s['cancel_requested']:
            try:
                arguments=validate_arguments(call['name'],call['arguments'])
                output=normalize_output(call['name'], self.tool(call['name'],arguments,self.context.owner_sub))
                status='success'
            except MCPError as exc:
                if exc.code=='mcp_cancelled': request_cancel(s)
            except Exception:
                pass
        # Native operations may finish after cancellation; never retain their result.
        if cancellation_requested(self.cancelled): request_cancel(s)
        if s['cancel_requested']:
            status='error'; output=None
        require_state_owner(s,self.user,conversation_id=self.cid,owns_conversation=self.lookup)
        if status=='success' and call['name']=='knowledge_search':
            try:
                authorize_evidence(output,self.context.owner_sub)
                existing={(p['document_id'],p['chunk_index']):p for p in s['retrieved_evidence']}
                for p in output:
                    prior=existing.get((p['document_id'],p['chunk_index']))
                    if prior is not None and any(prior[k]!=p[k] for k in ('text','filename','page')):
                        raise ValueError('Inconsistent evidence.')
            except Exception:
                status='error'; output=None
        if cancellation_requested(self.cancelled): request_cancel(s)
        if s['cancel_requested']:
            status='error'; output=None
        s['tool_history'].append(dict(call_id=call['call_id'],name=call['name'],status=status,output=output))
        s['pending_tool_call']=None
        if status=='success' and call['name']=='knowledge_search':
            existing={(p['document_id'],p['chunk_index']) for p in s['retrieved_evidence']}
            for p in output:
                key=(p['document_id'],p['chunk_index'])
                if key not in existing and len(s['retrieved_evidence'])<4:
                    s['retrieved_evidence'].append(deepcopy(p));existing.add(key)
        validate_state(s)
        return 'observe'

    def observe(self,s):
        s['execution_path'].append('advanced_observe')
        return 'plan' if self.boundary(s) else 'end'

    def final(self,s):
        if not self.boundary(s): return
        s['execution_path'].append('advanced_finalize')
        # A search that returned no evidence must not become an ungrounded answer.
        searches=[x for x in s['tool_history'] if x['name']=='knowledge_search']
        explicit_docs=bool(re.search(r'\b(?:knowledge base|uploaded documents?|my documents?|my files?|according to (?:my|the) document)\b',s['objective'],re.I))
        if s['tool_history'] and not any(x['status']=='success' for x in s['tool_history']):
            fail_run(s,'tool_error')
        elif (searches or explicit_docs) and not s['retrieved_evidence']:
            complete_run(s,'I could not find enough information in your uploaded documents to answer that.')
        else:
            if not self.evidence_authorized(s): return
            if not self.boundary(s): return
            try: reserve_model_call(s,purpose='final')
            except BudgetExceeded as exc: fail_run(s,exc.code);return
            try:
                answer=self.model(deepcopy(s),'final')
                answer=safe_text(answer,4000)
            except Exception:
                fail_run(s,'provider_error');return
            if not self.boundary(s): return
            if not self.evidence_authorized(s): return
            if not self.boundary(s): return
            citations=re.findall(r'\[(\d+)\]',answer)
            if s['retrieved_evidence'] and (not citations or any(len(x)>3 or not 1<=int(x)<=len(s['retrieved_evidence']) for x in citations)):
                fail_run(s,'provider_error');return
            complete_run(s,answer)
        validate_state(s)
