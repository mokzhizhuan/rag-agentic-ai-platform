const {test}=require('node:test');
const assert=require('node:assert/strict');
const {ReadGate,pollDelay,completionChanged,safeApiError,retryDelay,startVisiblePoll}=require('/tmp/request-polling-contracts/requestPolling.js');
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
test('visible active polling is three seconds',()=>assert.equal(pollDelay(true,false,true),3000));
test('idle relevant polling is thirty seconds',()=>assert.equal(pollDelay(true,true,false),30000));
test('idle other page discovers external jobs slowly',()=>assert.equal(pollDelay(true,false,false),60000));
test('hidden polling paused',()=>assert.equal(pollDelay(false,true,true),null));
test('bounded failure backoff',()=>{assert.equal(pollDelay(true,true,true,20),60000);assert.equal(pollDelay(true,true,true,2),12000);});
test('retry after is respected',()=>assert.equal(pollDelay(true,true,true,0,120000),120000));
test('historical completed job not repeatedly refreshed',()=>assert.equal(completionChanged(new Set([1,2]),new Set([1,2])),false));
test('new completed job detected',()=>assert.equal(completionChanged(new Set([1]),new Set([2,1])),true));
test('single flight coalesces concurrent reads',async()=>{const gate=new ReadGate(), d=deferred();let count=0;const f=async()=>{count++;await d.promise;};const a=gate.run(f),b=gate.run(f);d.resolve();await Promise.all([a,b]);assert.equal(count,1);});
test('invalidation prevents stale publish and serializes replacement',async()=>{const gate=new ReadGate(),d=deferred(),started=deferred();let saved=[],signal;const a=gate.run(async(s,current)=>{signal=s;started.resolve();await d.promise;if(current())saved.push('old');});await started.promise;gate.invalidate();assert.equal(signal.aborted,true);const b=gate.run(async(s,current)=>{if(current())saved.push('new');});assert.deepEqual(saved,[]);d.resolve();await Promise.all([a,b]);assert.deepEqual(saved,['new']);});
test('read errors do not permanently lock gate',async()=>{const gate=new ReadGate();await assert.rejects(gate.run(async()=>{throw Error('test');}));let done=false;await gate.run(async()=>{done=true;});assert.equal(done,true);});
test('safe status messages contain no server body',()=>{assert.equal(safeApiError(503),'503: Service temporarily unavailable.');assert.match(safeApiError(401),/Sign in/);});
test('retry header validated and fallback bounded',()=>{assert.equal(retryDelay('120'),120000);for(const x of [null,'-1','0','99999','invalid'])assert.equal(retryDelay(x),60000);});

const drain=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
function fakeEnv(){let hidden=false,now=0,callback,delay,wake;return {env:{hidden:()=>hidden,now:()=>now,schedule:(f,d)=>{callback=f;delay=d;return 1;},cancel:()=>{callback=undefined;delay=undefined;},subscribe:f=>{wake=f;return()=>{wake=undefined;};}},delay:()=>delay,hide:v=>{hidden=v;wake?.();},fire:()=>{const f=callback;now+=delay;callback=undefined;delay=undefined;f?.();},wake:()=>wake?.()};}
test('scheduler pauses on hidden and refreshes on visibility',async()=>{const f=fakeEnv();let count=0;const stop=startVisiblePoll({read:async()=>{count++;},active:()=>false,busy:()=>false,activeMs:3000,onError:()=>{}},f.env);await drain();assert.equal(count,1);assert.equal(f.delay(),30000);f.hide(true);assert.equal(f.delay(),undefined);f.hide(false);await drain();assert.equal(count,2);stop();assert.equal(f.delay(),undefined);});
test('scheduler never overlaps reads on focus or schedules before settle',async()=>{const f=fakeEnv(),d=deferred();let count=0;const stop=startVisiblePoll({read:async()=>{count++;await d.promise;},active:()=>true,busy:()=>false,activeMs:5000,onError:()=>{}},f.env);f.wake();f.wake();assert.equal(count,1);assert.equal(f.delay(),undefined);d.resolve();await drain();assert.equal(f.delay(),5000);stop();});
test('scheduler respects quota delay and stops cleanly',async()=>{const f=fakeEnv();let count=0;const stop=startVisiblePoll({read:async()=>{count++;throw Object.assign(Error('quota'),{retryAfterMs:120000});},active:()=>true,busy:()=>false,activeMs:3000,onError:()=>{}},f.env);await drain();assert.equal(f.delay(),120000);f.wake();assert.equal(count,1);assert.equal(f.delay(),120000);stop();assert.equal(f.delay(),undefined);});
test('scheduler skips while mutating',async()=>{const f=fakeEnv();let count=0,busy=true;const stop=startVisiblePoll({read:async()=>{count++;},active:()=>true,busy:()=>busy,activeMs:3000,onError:()=>{}},f.env);assert.equal(count,0);busy=false;f.fire();await drain();assert.equal(count,1);stop();});
