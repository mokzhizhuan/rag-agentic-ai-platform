const test=require('node:test');
const assert=require('node:assert/strict');
const {agentHttpError,chatSelectionError,PollRevision,fixtureActions,quotaHttpError}=require('../.integration-test-build/integration.js');

test('durable and advanced objective failures share a safe message',()=>{
  const expected='400: Invalid agent request. Check the objective and remove sensitive information.';
  assert.equal(agentHttpError(400,{detail:'Invalid request.'}),expected);
  assert.equal(agentHttpError(400,{detail:'Invalid advanced agent objective.'}),expected);
  assert.equal(agentHttpError(400,{}),expected);
});
test('unknown bodies and inherited properties cannot echo credentials',()=>{
  for(const body of [{detail:'sk-proj-'+ 'x'.repeat(40)},{detail:{private:'secret'}},['private'],null,{detail:'constructor'},{detail:'__proto__'}]){
    assert.equal(agentHttpError(400,body),'400: Invalid agent request. Check the objective and remove sensitive information.');
  }
});
test('authentication and server failure fallback messages',()=>{
  assert.match(agentHttpError(401,{}),/Sign in again/);
  assert.match(agentHttpError(403,{}),/access denied/);
  assert.match(agentHttpError(404,{}),/not found/);
  assert.match(agentHttpError(409,{}),/Refresh/);
  assert.match(agentHttpError(429,{}),/limit reached/);
  assert.equal(agentHttpError(500,{detail:'private database error'}),'500: Agent request failed. Check service availability.');
});
test('specific safe errors remain actionable',()=>{
  assert.match(agentHttpError(409,{detail:'Active run cannot be deleted.'}),/Cancel or finish/);
  assert.match(agentHttpError(429,{detail:'Agent queue full.'}),/Agent queue full/);
});
test('all five standard RAG routes accepted',()=>{
  for(const engine of ['custom','langchain','langgraph','llamaindex','langflow'])assert.equal(chatSelectionError(engine,'rag',0),null);
});
test('advanced mode only accepts LangGraph without attachments',()=>{
  for(const engine of ['custom','langchain','llamaindex','langflow'])assert.match(chatSelectionError(engine,'advanced',0),/requires LangGraph/);
  assert.equal(chatSelectionError('langgraph','advanced',0),null);
  assert.match(chatSelectionError('langgraph','advanced',1),/no attachments/);
});
test('Langflow cannot silently switch modes or use direct attachments',()=>{
  for(const mode of ['auto','agent'])assert.match(chatSelectionError('langflow',mode,0),/Standard RAG/);
  assert.match(chatSelectionError('langflow','rag',1),/indexed Knowledge Base/);
});
test('standard modes and attachment behavior retained for other engines',()=>{
  for(const engine of ['custom','langchain','langgraph','llamaindex'])for(const mode of ['auto','rag','agent'])assert.equal(chatSelectionError(engine,mode,1),null);
});
test('unknown selection rejected',()=>{
  assert.match(chatSelectionError('unknown','rag',0),/Unsupported/);
  assert.match(chatSelectionError('custom','unknown',0),/Unsupported/);
});
test('pending poll cannot overwrite a completed mutation',async()=>{
  const revision=new PollRevision();let release;
  const pending=new Promise(resolve=>{release=resolve;});
  let visible='awaiting_approval';
  const captured=revision.capture();
  const poll=pending.then(value=>{if(revision.isCurrent(captured))visible=value;});
  revision.invalidate();visible='failed';release('awaiting_approval');await poll;
  assert.equal(visible,'failed');assert.equal(revision.isCurrent(revision.capture()),true);
});
test('multiple selections invalidate older poll responses',()=>{
  const revision=new PollRevision();const a=revision.capture();revision.invalidate();const b=revision.capture();revision.invalidate();
  assert.equal(revision.isCurrent(a),false);assert.equal(revision.isCurrent(b),false);
});
test('manual fixture instructions distinguish reject and approve',()=>{
  assert.match(fixtureActions('manual-reject'),/Reject and stop.*Do not approve/);
  assert.match(fixtureActions('refinement-reject'),/Approve the first.*second approval.*Reject and stop/);
  assert.match(fixtureActions('manual-approve'),/Approve each/);
  assert.match(fixtureActions('missing-evidence'),/both automatic searches/);
});

const {agentCounterText,agentRetrievalText,messagesForTab,updateWorkspaceMessage}=require('../.integration-test-build/integration.js');
test('partial approval events show model counter only, including zero',()=>{
  assert.equal(agentCounterText({model_call_count:0},'multi'),'Models 0/10');
});
test('complete multi-agent counters retain all recorded values',()=>{
  assert.equal(agentCounterText({task_count:1,tool_call_count:1,model_call_count:0},'multi'),'Tasks 1/4 · Tools 1/5 · Models 0/10');
});
test('single agent counters use single-agent labels and caps',()=>{
  assert.equal(agentCounterText({iteration_count:0,tool_call_count:2,model_call_count:3},'single'),'Iterations 0/5 · Tools 2/5 · Models 3/6');
});
test('invalid or missing counters are omitted without inventing values',()=>{
  assert.equal(agentCounterText({task_count:-1,tool_call_count:NaN,model_call_count:'0'},'multi'),'');
  assert.equal(agentCounterText({tool_call_count:0,model_call_count:Infinity},'multi'),'Tools 0/5');
  assert.equal(agentCounterText({iteration_count:0.5},'single'),'');
});
test('retrieval coverage preserves valid zero values',()=>{
  assert.equal(agentRetrievalText({retrieval_round:1,retrieval_covered:0,retrieval_requested:1,retrieval_conflicts:0}),'Retrieval round 1/2 · Coverage 0/1 · Conflicts 0');
});
test('partial retrieval event does not print undefined or fictitious zero',()=>{
  assert.equal(agentRetrievalText({retrieval_round:1,retrieval_covered:0}),'Retrieval round 1/2');
  assert.equal(agentRetrievalText({retrieval_requested:1,retrieval_conflicts:-1}),'');
});
test('chat error never leaks to evaluation or diagnostics',()=>{
  const messages=updateWorkspaceMessage({},'chat','error','Rejected');
  assert.equal(messagesForTab(messages,'chat').error,'Rejected');
  assert.equal(messagesForTab(messages,'evaluation').error,'');
  assert.equal(messagesForTab(messages,'diagnostics').error,'');
});
test('late chat completion cannot overwrite another page error',()=>{
  let messages=updateWorkspaceMessage({},'documents','error','Upload error');
  messages=updateWorkspaceMessage(messages,'chat','error','Late chat error');
  assert.equal(messagesForTab(messages,'documents').error,'Upload error');
  assert.equal(messagesForTab(messages,'chat').error,'Late chat error');
});
test('dismissal and functional setters affect only the original field and tab',()=>{
  let messages=updateWorkspaceMessage({},'chat','error','A');
  messages=updateWorkspaceMessage(messages,'chat','notice','N');
  messages=updateWorkspaceMessage(messages,'create','error','B');
  messages=updateWorkspaceMessage(messages,'chat','error',previous=>previous+'!');
  assert.equal(messagesForTab(messages,'chat').error,'A!');
  messages=updateWorkspaceMessage(messages,'chat','error','');
  assert.deepEqual(messagesForTab(messages,'chat'),{error:'',notice:'N'});
  assert.equal(messagesForTab(messages,'create').error,'B');
});
test('updating a message is immutable and a no-op retains identity',()=>{
  const before={chat:{error:'A',notice:''}};
  assert.equal(updateWorkspaceMessage(before,'chat','error','A'),before);
  assert.equal(updateWorkspaceMessage(before,'chat','error','B').chat.error,'B');
  assert.equal(before.chat.error,'A');
});

test('grounded retrieval is opt-in and rejects incompatible routes',()=>{
  const {retrievalProfileError}=require('../.integration-test-build/integration.js');
  for(const engine of ['custom','langchain','llamaindex']) for(const profile of ['advanced','deep']) assert.equal(retrievalProfileError(profile,engine,'rag','ollama',0),null);
  for(const engine of ['langgraph','langflow']) assert.ok(retrievalProfileError('deep',engine,'rag','ollama',0));
  assert.ok(retrievalProfileError('deep','custom','auto','ollama',0));
  assert.ok(retrievalProfileError('deep','custom','rag','openai',0));
  assert.ok(retrievalProfileError('deep','custom','rag','ollama',1));
  assert.equal(retrievalProfileError('standard','langgraph','advanced','ollama',0),null);
});


test('quota errors accept bounded retry seconds without echoing untrusted headers',()=>{
  assert.match(quotaHttpError('24'), /24 seconds/);
  assert.match(quotaHttpError('86400'), /86400 seconds/);
  for(const value of [null,'0','-1','86401','1.5','2026-12-09','secret-token',' 5','1234567890']) {
    assert.equal(quotaHttpError(value),'429: Request or workload limit reached. Finish outstanding work or free storage before trying again.');
  }
});
