const test=require('node:test');
const assert=require('node:assert/strict');
const {buildComparisonRequest,parseComparisonResponse,effectiveChunking}=require('../.retrieval-test-build/retrievalComparison.js');
const base={question:' Bluebird? ',profiles:['standard','deep'],document_ids:null,filters:{},top_k:8,adaptive:true,score_gap:.15,max_chars:12000,answer:''};
test('normalized request preserves profile order and omits empty filters',()=>{
 const r=buildComparisonRequest({...base,profiles:['deep','standard'],filters:{format:'xlsx',row_min:'2',worksheet:'Inventory',section:''}});
 assert.equal(r.question,'Bluebird?');assert.deepEqual(r.profiles,['deep','standard']);assert.deepEqual(r.metadata_filters,{format:'xlsx',worksheet:'Inventory',row_min:2});assert.equal(r.document_ids,null);
});
test('invalid metadata and scope fail without widening',()=>{
 for(const patch of [{document_ids:[]},{document_ids:[2,2]},{document_ids:[-1]},{filters:{row_min:'3',row_max:'2'}},{filters:{page_min:'1e2'}},{filters:{format:'exe'}},{filters:{owner_sub:'b'}},{profiles:[]},{profiles:['deep','deep']},{top_k:NaN},{max_chars:12001},{score_gap:0}]) assert.throws(()=>buildComparisonRequest({...base,...patch}));
});
test('request snapshots inputs',()=>{
 const input={...base,document_ids:[2],profiles:['deep'],filters:{worksheet:'Inventory'}};const r=buildComparisonRequest(input);input.document_ids.push(3);input.profiles.push('standard');input.filters.worksheet='Other';assert.deepEqual(r.document_ids,[2]);assert.deepEqual(r.profiles,['deep']);assert.equal(r.metadata_filters.worksheet,'Inventory');
});
test('advanced chunking cannot leak into another ingestion engine',()=>{
 assert.equal(effectiveChunking('custom','hierarchical'),'hierarchical');assert.equal(effectiveChunking('langchain','semantic'),'standard');assert.equal(effectiveChunking('llamaindex','hierarchical'),'standard');
});
function fixture(){ const request=buildComparisonRequest({...base,profiles:['deep']});return {request,body:{version:'retrieval-comparison-v1',question:request.question,provider:'ollama',embedding_model:'test',framework:'custom',execution:'sequential',generation_performed:false,settings:request,results:[{profile:'deep',planned_queries:['Bluebird?'],retrieval_ms:0,candidate_count:1,raw_candidate_count:1,selected_count:1,retained_count:1,original_chars:4,context_chars:4,omitted_count:0,score_kind:'relative_rerank',adaptive_selection:null,query_diagnostics:[],evidence:[{chunk_id:1,document_id:1,filename:'a.txt',page:null,chunk_index:0,text:'test',score:0,citation_id:1,source:{},source_spans:[{start:0,end:4}]}],generation_required:true,abstention:null,grounding:null}]}}; }
test('measured zero metrics retained without fabricated values',()=>{const {request,body}=fixture();assert.equal(parseComparisonResponse(body,request).results[0].retrieval_ms,0);assert.equal(parseComparisonResponse(body,request).results[0].evidence[0].score,0);});
test('reject missing results and invalid counts or profiles',()=>{for(const mutate of [b=>b.results=[],b=>b.results[0].profile='standard',b=>b.results[0].context_chars=12001,b=>b.results[0].retained_count=0,b=>b.results[0].retrieval_ms=NaN,b=>b.generation_performed=true,b=>b.settings={...b.settings,top_k:2},b=>b.results[0].evidence[0].citation_id=2,b=>b.results[0].evidence[0].chunk_id=0,b=>b.results[0].grounding={status:'literal_match'}]){const {request,body}=fixture();mutate(body);assert.throws(()=>parseComparisonResponse(body,request));}});

const quality = require('../.retrieval-test-build/retrievalQuality.js');
require('node:test')('manual retrieval quality metrics',()=>{
    const assert=require('node:assert/strict');
    const q=quality.scoreQuality([9,2,4],[2,4,5],4);
    assert.equal(q.precision,.5);assert.equal(q.recall,2/3);assert.equal(q.mrr,.5);
    assert.ok(Math.abs(q.ndcg-(1/Math.log2(3)+.5)/(1+1/Math.log2(3)+.5))<1e-12);
});
require('node:test')('empty and invalid labels are explicit',()=>{
    const assert=require('node:assert/strict');
    assert.deepEqual(quality.parseRelevanceLabels('45, 46'),[45,46]);
    assert.throws(()=>quality.parseRelevanceLabels('45,45'));
    assert.throws(()=>quality.parseRelevanceLabels('0'));
    assert.equal(quality.scoreQuality([],[],8).recall,null);
    assert.equal(quality.scoreQuality([45],[],8).emptyCorrect,false);
});
