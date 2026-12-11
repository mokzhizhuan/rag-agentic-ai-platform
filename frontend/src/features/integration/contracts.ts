export type Row = Record<string, unknown>;
export type Catalog = {schema:string; frameworks:{id:string;label:string}[]; providers:string[]; operations:string[]; capabilities:{operation:string;engine:string;provider:string;pipeline:string;streaming:boolean;conditional:boolean}[];runtime_verified:false};
export type Activity = {kind:string;id:string;name?:string|null;status:string;created_at:string;elapsed_ms:number|null;failure_category:string|null};
export const kinds=['workflow','generation','agent','quality','approval','ingestion'] as const;
export const states=['queued','running','awaiting_approval','approved','completed','failed','cancelled','interrupted','expired','rejected','unknown'];
export const schemas={catalog:'ai-capabilities-v1',lifecycle:'ai-lifecycle-v1',quality:'ai-quality-provenance-v1'} as const;
export function record(x:unknown):Row {if(!x||typeof x!=='object'||Array.isArray(x))throw Error('Invalid response');return x as Row;}
export function envelope(x:unknown,schema:string):Row {const r=record(x);if(r.schema!==schema)throw Error('Unsupported response schema');return r;}
export function rows(x:unknown):Row[]{if(!Array.isArray(x))throw Error('Invalid list');return x.map(record);}
export function string(x:unknown):string {return typeof x==='string'?x:'Unavailable';}
export function number(x:unknown):string {return typeof x==='number'&&Number.isFinite(x)?x.toLocaleString('en-US',{maximumFractionDigits:3}):'Unavailable';}
export function metricScore(x:unknown):string {const r=record(x);return r.status==='success'&&typeof r.score==='number'&&Number.isFinite(r.score)&&r.score>=-1.000001&&r.score<=1.000001?number(r.score):'Unavailable';}
export function label(x:unknown):string{return string(x).replaceAll('_',' ');}
export function activityPath(kind:string,id:string,timeline=false):string {if(!kinds.some(k=>k===kind))throw Error('Invalid kind'); const valid=['workflow','agent','quality','approval'].includes(kind)?uuid(id):/^[1-9][0-9]{0,18}$/.test(id);if(!valid)throw Error('Invalid identity');return `/api/lifecycle/activities/${kind}/${id}/${timeline?'timeline/':''}`;}
export function uuid(id:string):boolean{return /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id);}
export function workflowPath(id:string,section:''|'evidence'|'artifact'=''):string {if(!uuid(id))throw Error('Invalid workflow identity');return `/api/quality-provenance/workflows/${id}/${section?section+'/':''}`;}
export function query(path:string,fields:Record<string,string|number|undefined>):string {const q=new URLSearchParams();for(const [k,v] of Object.entries(fields))if(v!==undefined&&v!=='')q.set(k,String(v));return path+(q.size?'?'+q.toString():'');}
export function nextOffset(x:unknown):number|null {return typeof x==='number'&&Number.isInteger(x)&&x>=0&&x<=500?x:null;}
export function catalog(x:unknown):Catalog {const r=envelope(x,schemas.catalog);if(r.runtime_verified!==false||!Array.isArray(r.providers)||!r.providers.every(v=>typeof v==='string')||!Array.isArray(r.operations)||!r.operations.every(v=>typeof v==='string')||!rows(r.frameworks).every(v=>typeof v.id==='string'&&typeof v.label==='string')||!rows(r.capabilities).every(v=>['operation','engine','provider','pipeline'].every(k=>typeof v[k]==='string')&&typeof v.streaming==='boolean'&&typeof v.conditional==='boolean'))throw Error('Invalid capability catalog');return r as Catalog;}
