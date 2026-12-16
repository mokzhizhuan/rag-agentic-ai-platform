export const engines = ['custom','langchain','langgraph','llamaindex'] as const;
export const formats = {text:'txt',json:'json',markdown:'md',pdf:'pdf',csv:'csv',word:'docx',excel:'xlsx',powerpoint:'pptx'} as const;
export type Engine = typeof engines[number];
export type Format = keyof typeof formats;
export type Step = 'retrieve'|'approve'|'synthesize'|'evaluate'|'tool'|'artifact';
export type ToolName = 'calculator'|'knowledge_search'|'document_metadata';
export type ToolConfig = {name:ToolName;transport:'native'|'mcp';expression:string};
export type Row = {id:string;type:Step;inputs:Record<string,string>;engine?:Engine;provider?:'ollama';tool?:ToolName;transport?:'native'|'mcp';arguments?:Record<string,string>;format?:Format};
export type Definition = {schema:1;steps:Step[]}|{schema:2;steps:Step[];engine:Engine;provider:'ollama'}|{schema:3|4|5;steps:Row[]};
export const labels:Record<Step,string> = {retrieve:'Retrieve evidence',approve:'Human approval',synthesize:'Grounded answer',evaluate:'Literal citation evaluation',tool:'Governed tool',artifact:'Artifact export'};
export function describe(step:Step|Row):string {
    if(typeof step==='string') return labels[step] ?? 'Unknown step';
    return (labels[step.type] ?? 'Unknown step') + (step.type==='tool'?` — ${step.tool} (${step.transport})`:step.type==='artifact'?` — ${step.format}`:step.type==='synthesize'?` — ${step.engine} / ${step.provider}`:'');
}
export function buildDefinition(schema:number,engine:Engine,approval:boolean,evaluate:boolean,tools:ToolConfig[],format:Format):Definition {
    if(![1,2,3,4,5].includes(schema)||!engines.includes(engine)) throw new Error('Unsupported workflow configuration.');
    if(schema>=4&&!approval) throw new Error('Human approval is required.');
    if(tools.length>3||(schema===4&&!tools.length)||(schema<4&&tools.length)) throw new Error('Invalid governed tool count.');
    if(schema===5&&!Object.hasOwn(formats,format)) throw new Error('Unsupported export format.');
    const simple:Step[]=['retrieve',...(approval?['approve' as const]:[]),'synthesize',...(evaluate?['evaluate' as const]:[])];
    if(schema===1) return {schema,steps:simple};
    if(schema===2) return {schema,steps:simple,engine,provider:'ollama'};
    const rows:Row[]=[{id:'retrieve_evidence',type:'retrieve',inputs:{question:'workflow.question',document_ids:'workflow.document_ids'}}];
    if(approval) rows.push({id:'human_review',type:'approve',inputs:{evidence:'retrieve_evidence.evidence'}});
    for(const [i,t] of tools.entries()) {
        if(!['calculator','knowledge_search','document_metadata'].includes(t.name)||!['native','mcp'].includes(t.transport)||(t.name!=='calculator'&&t.transport!=='native')) throw new Error('Unsupported tool or transport.');
        const inputs:Record<string,string>={approval:'human_review.approval'};
        const args:Record<string,string>={};
        if(t.name==='calculator') {const expr=t.expression.trim();if(!expr||expr.length>200||/[\r\n]/.test(expr)) throw new Error('Enter a bounded arithmetic expression.');args.expression=expr;}
        else {inputs.document_ids='workflow.document_ids';if(t.name==='knowledge_search') inputs.question='workflow.question';}
        rows.push({id:`tool_${i+1}`,type:'tool',tool:t.name,transport:t.transport,arguments:args,inputs});
    }
    const inputs:Record<string,string>={question:'workflow.question',evidence:'retrieve_evidence.evidence'};
    if(approval) inputs.approval='human_review.approval';
    rows.push({id:'generate_answer',type:'synthesize',engine,provider:'ollama',inputs});
    if(evaluate) rows.push({id:'validate_answer',type:'evaluate',inputs:{answer:'generate_answer.answer',evidence:'retrieve_evidence.evidence'}});
    if(schema===5) rows.push({id:'export_result',type:'artifact',format,inputs:{answer:'generate_answer.answer',approval:'human_review.approval'}});
    return {schema:schema as 3|4|5,steps:rows};
}
export function documentScope(text:string,schema:number):number[]|null {
    if(!text.trim()) {if(schema>=3) throw new Error('Explicit document IDs are required for this schema.');return null;}
    const ids=text.split(',').map(x=>{const s=x.trim();if(!/^[1-9][0-9]*$/.test(s)||!Number.isSafeInteger(Number(s))||Number(s)>2147483647) throw new Error('Enter positive integer document IDs.');return Number(s);});
    if(ids.length>20||new Set(ids).size!==ids.length) throw new Error('Select 1–20 distinct documents.');
    return ids.sort((a,b)=>a-b);
}
export type Artifact = {format:Format;filename:string;byte_size:number;sha256:string;policy:string;download_path:string};
export function artifactPath(runId:string,a:Artifact):string {
    const path=`/api/workflows/runs/${runId}/artifact/`;
    if(!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(runId)||!a||!Object.hasOwn(formats,a.format)||a.filename!==`workflow-${runId}.${formats[a.format]}`||a.download_path!==path||a.policy!=='enterprise-grounded-export-v1'||!Number.isInteger(a.byte_size)||a.byte_size<1||a.byte_size>1048576||!/^[0-9a-f]{64}$/.test(a.sha256)) throw new Error('Invalid artifact metadata.');
    return path;
}
export async function verifyBlob(blob:Blob,a:Artifact):Promise<void> {
    if(!(blob instanceof Blob)||blob.size!==a.byte_size||blob.size>1048576) throw new Error('Artifact size mismatch.');
    const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await blob.arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('');
    if(hash!==a.sha256) throw new Error('Artifact integrity mismatch.');
}
