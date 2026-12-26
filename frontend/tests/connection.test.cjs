const {test}=require('node:test');
const assert=require('node:assert/strict');
const {sendRequest,freshToken,ConnectionMonitor}=require('/tmp/connection-contracts/connection.js');
const {pageFromPath,pathForPage}=require('/tmp/connection-contracts/routes.js');

const reply=(status,headers={})=>({status,ok:status<400,headers:{get:name=>headers[name]??null},body:{cancel:async()=>{}}});
function setup(outcomes){
  const calls=[],waits=[],monitor=new ConnectionMonitor();
  const env={fetch:async(url,init)=>{calls.push(init);const next=outcomes.shift();if(next instanceof Error)throw next;if(typeof next==='function')return next(init);return next;},
    wait:async ms=>{waits.push(ms);},random:()=>.5,monitor};
  return {calls,waits,monitor,env};
}
const network=()=>new TypeError('Failed to fetch');

test('a read is retried through a short outage and returns the answer',async()=>{
  const s=setup([network(),reply(503),reply(200)]);
  assert.equal((await sendRequest('u',{},s.env)).status,200);
  assert.equal(s.calls.length,3);assert.ok(s.waits[1]>s.waits[0]);assert.equal(s.monitor.online,true);
});
test('a read stops after three attempts and reports the connection as lost',async()=>{
  const s=setup([network(),network(),network(),reply(200)]);
  await assert.rejects(sendRequest('u',{},s.env),/Cannot reach the server/);
  assert.equal(s.calls.length,3);assert.equal(s.monitor.online,false);
});
test('a change is never sent twice',async()=>{
  for(const method of ['POST','PATCH','PUT','DELETE']){
    const a=setup([network(),reply(200)]);await assert.rejects(sendRequest('u',{method},a.env));assert.equal(a.calls.length,1);
    const b=setup([reply(503),reply(200)]);assert.equal((await sendRequest('u',{method},b.env)).status,503);assert.equal(b.calls.length,1);
  }
});
test('answers that a retry cannot improve are returned at once',async()=>{
  for(const status of [400,403,404,409,429,500]){const s=setup([reply(status),reply(200)]);assert.equal((await sendRequest('u',{},s.env)).status,status);assert.equal(s.calls.length,1);}
});
test('a server that asks for a longer pause is not hurried',async()=>{
  const s=setup([reply(503,{'Retry-After':'60'}),reply(200)]);assert.equal((await sendRequest('u',{},s.env)).status,503);assert.equal(s.calls.length,1);
});
test('cancelling stops retries and does not count as a lost connection',async()=>{
  const c=new AbortController();const s=setup([()=>{c.abort();throw c.signal.reason;},reply(200)]);
  await assert.rejects(sendRequest('u',{signal:c.signal},s.env),{name:'AbortError'});
  assert.equal(s.calls.length,1);assert.equal(s.monitor.online,true);
});
test('cancelling during the pause prevents the next attempt',async()=>{
  const c=new AbortController();const s=setup([network(),reply(200)]);s.env.wait=async()=>{c.abort();};
  await assert.rejects(sendRequest('u',{signal:c.signal},s.env),{name:'AbortError'});assert.equal(s.calls.length,1);
});
test('a request that hangs is ended by its time limit and not repeated',async()=>{
  const hang=init=>new Promise((_,no)=>init.signal.addEventListener('abort',()=>no(init.signal.reason)));
  const s=setup([hang,reply(200)]);s.env.timeout=20;
  await assert.rejects(sendRequest('u',{},s.env),/too long/);assert.equal(s.calls.length,1);
});
test('a valid sign-in survives a brief identity server outage',async()=>{
  const kc=(token,expired)=>({token,updateToken:async()=>{throw Error('down');},isTokenExpired:()=>expired});
  assert.equal(await freshToken(kc('t',false)),'t');
  await assert.rejects(freshToken(kc('t',true)),/401/);await assert.rejects(freshToken(kc(undefined,false)),/401/);
});
test('recovery is announced once and polling stops afterwards',async()=>{
  const m=new ConnectionMonitor(),seen=[],timers=[];let up=false,probes=0;
  m.subscribe(()=>seen.push(m.online));
  const stop=m.watch(async()=>{probes++;return up;},{schedule:(f,ms)=>{timers.push([f,ms]);return timers.length;},cancel:()=>{},hidden:()=>false});
  m.report(false);m.report(false);assert.deepEqual(seen,[false]);
  await timers[0][0]();assert.ok(timers[1][1]>timers[0][1]);up=true;await timers[1][0]();
  assert.deepEqual(seen,[false,true]);assert.equal(m.recoveries,1);assert.equal(probes,2);assert.equal(timers.length,2);stop();
});
test('a hidden tab does not probe',async()=>{
  const m=new ConnectionMonitor(),timers=[];let probes=0;
  m.watch(async()=>{probes++;return false;},{schedule:(f)=>{timers.push(f);return 1;},cancel:()=>{},hidden:()=>true});
  m.report(false);await timers[0]();assert.equal(probes,0);
});
test('every page has its own address and unknown addresses open home',()=>{
  for(const page of ['chat','documents','create','models','integration'])assert.equal(pageFromPath(pathForPage(page)),page);
  assert.equal(pathForPage('overview'),'/');assert.equal(pageFromPath('/'),'overview');
  for(const path of ['/nope','/chat/extra','/constructor','//evil.example','/%E0%A4%A'])assert.equal(pageFromPath(path),'overview');
  assert.equal(pageFromPath('/chat/'),'chat');
});
test('offline, too slow, signed out and not permitted are four different messages',async()=>{
  const {safeApiError}=require('/tmp/connection-contracts/requestPolling.js');
  const hang=init=>new Promise((_,no)=>init.signal.addEventListener('abort',()=>no(init.signal.reason)));
  const text=async(outcomes,timeout)=>{const s=setup(outcomes);if(timeout)s.env.timeout=timeout;return sendRequest('u',{},s.env).then(r=>safeApiError(r.status),e=>e.message);};
  const seen=[await text([network(),network(),network()]),await text([hang],20),await text([reply(401)]),await text([reply(403)])];
  for(const [n,pattern] of [/Cannot reach the server/,/too long/,/Sign in again/,/Access denied/].entries())assert.match(seen[n],pattern);
  assert.equal(new Set(seen).size,4);
});
