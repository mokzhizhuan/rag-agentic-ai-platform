const test = require('node:test');
const assert = require('node:assert/strict');
const { ChatSseParser, readChatStream } = require('../.chat-stream-test-build/chatStream.js');
const bytes = s => new TextEncoder().encode(s);
const frame = (event, payload, nl='\n') => `event: ${event}${nl}data: ${JSON.stringify(payload)}${nl}${nl}`;
const done = {conversation:{id:1},user_message:{id:2,role:'user',content:'q',sources:[]},assistant_message:{id:3,role:'assistant',content:'a',sources:[]}};
function parse(chunks) { const events=[]; const p=new ChatSseParser(e=>events.push(e)); chunks.forEach(c=>p.push(c)); p.finish(); return events; }
function stream(...chunks) { return new ReadableStream({start(c){chunks.forEach(x=>c.enqueue(bytes(x)));c.close();}}); }
test('LF frames and multiple events',()=>assert.equal(parse([bytes(frame('token',{text:'a'})+frame('done',done))]).length,2));
test('CRLF split at every byte boundary',()=>{const b=bytes(frame('token',{text:'hello'},'\r\n'));for(let i=0;i<=b.length;i++) assert.equal(parse([b.slice(0,i),b.slice(i)])[0].payload.text,'hello');});
test('CR only delimiters',()=>assert.equal(parse([bytes(frame('token',{text:'a'},'\r'))]).length,1));
test('UTF8 split into single bytes',()=>assert.equal(parse(Array.from(bytes(frame('token',{text:'你好🙂'})),x=>Uint8Array.of(x)))[0].payload.text,'你好🙂'));
test('comments and multiline JSON',()=>assert.equal(parse([bytes(': ping\nevent: token\ndata: {\ndata: "text":"hi"}\n\n')])[0].payload.text,'hi'));
test('invalid JSON rejected',()=>assert.throws(()=>parse([bytes('event: token\ndata: {\n\n')]),/Invalid JSON/));
test('null payload rejected',()=>assert.throws(()=>parse([bytes(frame('token',null))]),/Invalid token/));
test('invalid token type rejected',()=>assert.throws(()=>parse([bytes(frame('token',{text:1}))]),/Invalid token/));
test('invalid done rejected',()=>assert.throws(()=>parse([bytes(frame('done',{conversation:{id:1}}))]),/Invalid done/));
test('truncated done rejected',()=>assert.throws(()=>parse([bytes(frame('done',done).slice(0,-1))]),/Incomplete/));
test('oversized frame rejected',()=>{const p=new ChatSseParser(()=>{},10);assert.throws(()=>p.push(bytes('data: 123456789')),/size limit/);});
test('SSE error rejected despite successful HTTP transport',async()=>{const s=stream(frame('error',{detail:'synthetic failure'}));await assert.rejects(readChatStream(s,()=>{}),/Chat streaming failed/);assert.equal(s.locked,false);});
test('recognized SSE error codes show safe messages', async () => {
    for (const [code, expected] of [
        ['provider_unavailable', /selected AI provider could not respond/],
        ['invalid_calculation', /Unable to calculate/],
        ['conversation_busy', /conversation is still generating/],
    ]) {
        const body = stream(frame('error', {code, detail: 'private upstream detail'}));
        await assert.rejects(readChatStream(body, () => {}), expected);
    }
});
test('EOF without done rejected',async()=>{await assert.rejects(readChatStream(stream(frame('token',{text:'a'})),()=>{}),/before the answer was saved/);});
test('done dispatched once and reader released',async()=>{const s=stream(frame('done',done)+frame('done',done));let n=0;await readChatStream(s,()=>n++);assert.equal(n,1);assert.equal(s.locked,false);});
test('known graph, source and memory events accepted',()=>{const data=[['graph_node',{node:'generate'}],['graph_route',{route:'general'}],['graph_tool_error',{message:'x'}],['sources',{sources:[{filename:'a'}]}],['memory_saved',{memories:[{id:1,content:'x'}]}],['status',{message:'working'}],['tool',{name:'general',status:'selected'}]];assert.equal(parse([bytes(data.map(([e,p])=>frame(e,p)).join(''))]).length,data.length);});
test('unknown future object event accepted',()=>assert.equal(parse([bytes(frame('future_event',{value:1}))])[0].event,'future_event'));
test('reader cancelled after error',async()=>{let cancelled=false;const s=new ReadableStream({start(c){c.enqueue(bytes(frame('error',{detail:'x'})));},cancel(){cancelled=true;}});await assert.rejects(readChatStream(s,()=>{}),/Chat streaming failed/);assert.equal(cancelled,true);});


test('pre-aborted signal rejects and releases reader', async()=>{const c=new AbortController();c.abort();const s=stream(frame('done',done));await assert.rejects(readChatStream(s,()=>assert.fail('event delivered'),c.signal),{name:'AbortError'});assert.equal(s.locked,false);});
test('abort while waiting for bytes cancels reader',async()=>{const c=new AbortController();let cancelled=false;const s=new ReadableStream({cancel(){cancelled=true;}});const pending=readChatStream(s,()=>assert.fail('event delivered'),c.signal);c.abort();await assert.rejects(pending,{name:'AbortError'});assert.equal(cancelled,true);assert.equal(s.locked,false);});
test('abort during token callback prevents later completion',async()=>{const c=new AbortController();const seen=[];const s=stream(frame('token',{text:'a'})+frame('done',done));await assert.rejects(readChatStream(s,e=>{seen.push(e.event);c.abort();},c.signal),{name:'AbortError'});assert.deepEqual(seen,['token']);assert.equal(s.locked,false);});
test('completion remains authoritative if abort follows done',async()=>{const c=new AbortController();const seen=[];const s=stream(frame('done',done));await readChatStream(s,e=>{seen.push(e.event);c.abort();},c.signal);assert.deepEqual(seen,['done']);assert.equal(s.locked,false);});
test('a provider that stops partway is reported as partial',async()=>{const {PartialAnswerError}=require('../.chat-stream-test-build/chatStream.js');const s=stream(frame('token',{text:'half'})+frame('error',{code:'partial_answer',detail:'x'}));let text='';await assert.rejects(readChatStream(s,e=>{text+=e.payload.text;}),e=>e instanceof PartialAnswerError);assert.equal(text,'half');assert.equal(s.locked,false);});
