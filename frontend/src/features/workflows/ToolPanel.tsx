import { useCallback, useEffect, useRef, useState } from 'react';
import { ragText } from '../../ragLanguage';
import type { createApi } from '../../services/api';

type Tool = {name:string;version:string;description:string;writes:boolean};
type Doc = {document_id:number;filename:string;status:string;passages:number};
type Request = {id:string;tool:string;tool_version:string;arguments:Record<string,string|number>;digest:string;status:string;error_code:string;mine:boolean;can_decide:boolean;can_check:boolean;writes:boolean;created_at:string;expires_at:string;result:{total?:number;documents?:Doc[]}|null;exchange:{protocol?:string;server?:string;sdk?:string};events:{status:string;at:string}[];draft:{title:string;body:string}|null};
type State = {enabled:boolean;separate_approver:boolean;tools:Tool[];requests:Request[]};

const root = '/api/workflows/tools/';
const names:Record<string,string> = {library_overview:'List my documents',create_draft:'Save a draft note'};
const statuses:Record<string,string> = {pending:'Waiting for approval',approved:'Approved',running:'Running',completed:'Completed',failed:'Not done',rejected:'Rejected',expired:'Expired',uncertain:'Result unknown'};
const reasons:Record<string,string> = {
    tool_timeout:'The tool did not answer in time.', tool_unavailable:'The tool could not be started.', tool_failed:'The tool reported a problem.',
    tool_changed:'The tool changed after this request. Create a new one.', request_changed:'This request changed after it was shown. Nothing was done.',
    tool_not_allowed:'You are not allowed to use this tool.', approval_invalid:'The approval is no longer valid.', not_applied:'Checked: nothing was saved.', request_expired:'This request expired. Create a new one.',
};

export function ToolPanel({api}:{api:ReturnType<typeof createApi>}) {
    const [state,setState] = useState<State|null>(null);
    const [tool,setTool] = useState(''), [title,setTitle] = useState(''), [body,setBody] = useState(''), [contains,setContains] = useState('');
    const [busy,setBusy] = useState(false), [error,setError] = useState('');
    const pending = useRef<{content:string;id:string}|null>(null);
    const load = useCallback(async(signal?:AbortSignal)=>{const next:State=await api(root,{signal});if(!signal?.aborted)setState(next);},[api]);
    useEffect(()=>{const c=new AbortController();load(c.signal).catch(()=>{});return ()=>c.abort();},[load]);
    if(!state?.enabled||(!state.tools.length&&!state.requests.length)) return null;
    const chosen = state.tools.find(t=>t.name===tool)??state.tools[0];
    const act = async(fn:()=>Promise<unknown>)=>{
        setBusy(true);setError('');
        try{await fn();}catch(e){setError(e instanceof Error?e.message:'');}
        finally{await load().catch(()=>{});setBusy(false);}
    };
    const send = (path:string,value:unknown,method='POST')=>api(root+path,{method,...(value===null?{}:{headers:{'Content-Type':'application/json'},body:JSON.stringify(value)})},method==='DELETE'?'blob':'json');
    const ask = ()=>act(async()=>{
        const args = chosen.name==='create_draft'?{title:title.trim(),body:body.trim()}:contains.trim()?{contains:contains.trim()}:{};
        const content = JSON.stringify([chosen.name,args]);
        // Sending the same thing again after a lost reply reuses the request instead of making a second one.
        if(pending.current?.content!==content) pending.current={content,id:crypto.randomUUID()};
        await send('requests/',{request_id:pending.current.id,tool:chosen.name,arguments:args});
        pending.current=null;setTitle('');setBody('');
    });
    return <article className="tool-panel" aria-labelledby="tool-panel-title"><h3 id="tool-panel-title">{ragText('Local tools')}</h3>
        <p>{ragText('Tools run inside this workspace. They cannot open web addresses or send anything.')}{state.separate_approver&&<> {ragText('Someone else must approve your drafts.')}</>}</p>
        {error&&<p className="error" role="alert">{ragText(error)}</p>}
        {chosen&&<form onSubmit={e=>{e.preventDefault();void ask();}}>
            <label>{ragText('Tool')}<select value={chosen.name} disabled={busy} onChange={e=>setTool(e.target.value)}>{state.tools.map(t=><option key={t.name} value={t.name}>{ragText(names[t.name]??t.name)}</option>)}</select></label>
            {chosen.name==='create_draft'?<>
                <label>{ragText('Title')}<input required maxLength={120} value={title} disabled={busy} onChange={e=>setTitle(e.target.value)}/></label>
                <label>{ragText('Text')}<textarea required rows={4} maxLength={4000} value={body} disabled={busy} onChange={e=>setBody(e.target.value)}/></label></>
            :<label>{ragText('Name contains (optional)')}<input maxLength={80} value={contains} disabled={busy} onChange={e=>setContains(e.target.value)}/></label>}
            <button type="submit" className="primary" disabled={busy||(chosen.name==='create_draft'&&(!title.trim()||!body.trim()))}>{busy?ragText('Working…'):chosen.writes?ragText('Ask for approval'):ragText('Run tool')}</button>
        </form>}
        <ul className="tool-requests" aria-label={ragText('Tool requests')}>{state.requests.map(r=><li key={r.id}>
            <p><strong>{ragText(names[r.tool]??r.tool)}</strong> <span role="status">{ragText(statuses[r.status]??r.status)}</span> <time dateTime={r.created_at}>{new Date(r.created_at).toLocaleString()}</time></p>
            {!r.mine&&<p>{ragText('Requested by someone else.')}</p>}
            {r.error_code&&<p>{ragText(reasons[r.error_code]??'The tool request failed. Refresh and try again.')}</p>}
            {r.writes&&!r.draft&&<dl><div><dt>{ragText('Title')}</dt><dd>{r.arguments.title}</dd></div><div><dt>{ragText('Text')}</dt><dd>{r.arguments.body}</dd></div></dl>}
            {r.can_decide&&<><p>{ragText('Exactly this text will be saved as a draft. It is not sent to anyone.')} {ragText('Expires')} {new Date(r.expires_at).toLocaleTimeString()}</p>
                <div className="workflow-actions"><button className="primary" disabled={busy} onClick={()=>act(()=>send(`requests/${r.id}/decision/`,{decision:'approve',digest:r.digest}))}>{ragText('Approve')}</button>
                <button disabled={busy} onClick={()=>act(()=>send(`requests/${r.id}/decision/`,{decision:'reject',digest:r.digest}))}>{ragText('Reject')}</button></div></>}
            {r.draft&&<dl><div><dt>{ragText('Title')}</dt><dd>{r.draft.title}</dd></div><div><dt>{ragText('Text')}</dt><dd>{r.draft.body}</dd></div></dl>}
            {r.result?.documents&&(r.result.documents.length?<ul>{r.result.documents.map(d=><li key={d.document_id}>{d.filename} · {ragText(d.status)} · {ragText('Passages')}: {d.passages}</li>)}</ul>:<p>{ragText('No matching documents.')}</p>)}
            {r.status==='uncertain'&&<p>{ragText('The reply was lost. Check what happened before trying again.')}</p>}
            <div className="workflow-actions">{r.can_check&&<button disabled={busy} onClick={()=>act(()=>send(`requests/${r.id}/reconcile/`,{}))}>{ragText('Check what happened')}</button>}
            {r.mine&&!['approved','running','uncertain'].includes(r.status)&&<button disabled={busy} onClick={()=>{if(!r.draft||confirm(ragText('Delete this draft?')))void act(()=>send(`requests/${r.id}/`,null,'DELETE'));}}>{ragText('Delete')}</button>}</div>
            <details><summary>{ragText('Technical details')}</summary><p><code>{r.tool} {r.tool_version}</code> · <code>{r.digest.slice(0,12)}</code>{r.exchange.protocol&&` · MCP ${r.exchange.protocol} · ${r.exchange.server} · SDK ${r.exchange.sdk}`}</p><ol>{r.events.map((e,i)=><li key={i}>{ragText(statuses[e.status]??(e.status==='requested'?'Requested':e.status))} · {new Date(e.at).toLocaleTimeString()}</li>)}</ol></details>
        </li>)}</ul>
    </article>;
}
