import {useState} from 'react'
import {useRagLanguage} from '../../ragLanguage'
import type {Workspace} from '../../hooks/useWorkspace'

const labels = {
    en:['Research lab','Synthetic benchmark','Live evidence','Select 1–8 ready documents','Question','Run','Running…','Check documents and local model','No evidence','All','Method','Shared terms'],
    'zh-CN':['研究实验室','模拟基准测试','实时证据','选择 1–8 份已就绪文档','问题','运行','运行中…','检查文档和本地模型','没有证据','全部','方法','共同词语'],
    ja:['研究ラボ','合成ベンチマーク','実データ検索','準備済みの文書を1～8件選択','質問','実行','実行中…','文書とローカルモデルを確認してください','根拠なし','すべて','方式','共通語'],
    ko:['연구실','합성 벤치마크','실시간 근거','준비된 문서 1~8개 선택','질문','실행','실행 중…','문서 및 로컬 모델 확인','근거 없음','전체','방법','공통 용어']
}
type Result = {
    metrics?: Record<string, Record<string, Record<string, number>>>
    evidence?: {chunk_id:number,filename:string,excerpt:string}[]
    links?: {left:number,right:number,entities:string[]}[]
    trace?: {tool:string,elapsed_ms:number}[]
    ms?:number
}

export function ResearchPanel({workspace}:{workspace:Workspace}) {
    const t=labels[useRagLanguage()]
    const [q,setQ]=useState('')
    const [ids,setIds]=useState<number[]>([])
    const [lang,setLang]=useState('all')
    const [k,setK]=useState(2)
    const [busy,setBusy]=useState(false)
    const [error,setError]=useState(false)
    const [data,setData]=useState<Result>()
    const ready=workspace.docs.filter(d=>d.status==='ready')
    const valid=ids.length>0 && ids.length<=8 && ids.every(id=>ready.some(d=>d.id===id))
    async function request(live:boolean){
        setBusy(true); setError(false); setData(undefined)
        try {
            const response=await workspace.api('/api/knowledge/research-lab/',{
                method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify(live?{question:q,ids}:{k})})
            setData(response as Result)
        } catch { setError(true) } finally { setBusy(false) }
    }
    const columns=['Recall','Precision','MRR','nDCG','Abstention']
    return <details style={{marginBlock:20}}>
        <summary style={{cursor:'pointer',fontWeight:700}}>{t[0]}</summary>
        <fieldset disabled={busy} style={{minWidth:0,display:'grid',gap:12,border:0}}>
            <strong>{t[1]}</strong>
            <div style={{display:'flex',gap:8,flexWrap:'wrap'}}>
                <select aria-label="K" value={k} onChange={e=>{setK(Number(e.target.value));setData(undefined)}}>
                    <option value={1}>K = 1</option><option value={2}>K = 2</option>
                </select>
                <select aria-label={t[1]} value={lang} onChange={e=>setLang(e.target.value)}>
                    {['all','en','zh','ja','ko'].map(l=><option key={l} value={l}>{l==='all'?t[9]:l.toUpperCase()}</option>)}
                </select>
                <button type="button" onClick={()=>void request(false)}>{t[5]}</button>
            </div>
            {data?.metrics && <div style={{overflowX:'auto'}}><table style={{width:'100%'}}>
                <thead><tr><th>{t[10]}</th>{columns.map(c=><th key={c}>{c}</th>)}</tr></thead>
                <tbody>{Object.entries(data.metrics[lang]).map(([name,row])=><tr key={name}>
                    <th>{name}</th>{columns.map(c=><td key={c}>{(100*row[c]).toFixed(1)}%</td>)}
                </tr>)}</tbody></table></div>}
            <strong>{t[2]}</strong>
            <div style={{maxHeight:160,overflow:'auto'}}>{t[3]}
                {ready.map(d=><label key={d.id} style={{display:'block'}}>
                    <input type="checkbox" checked={ids.includes(d.id)}
                        onChange={e=>{setData(undefined);setIds(e.target.checked?[...ids,d.id]:ids.filter(i=>i!==d.id))}}/>
                    {d.filename}</label>)}
            </div>
            <input placeholder={t[4]} aria-label={t[4]} maxLength={1000} value={q}
                onChange={e=>{setData(undefined);setQ(e.target.value)}}/>
            <button type="button" disabled={!valid||q.trim().length<2} onClick={()=>void request(true)}>{t[5]}</button>
        </fieldset>
        {busy&&<p role="status">{t[6]}</p>}
        {error&&<p role="alert">{t[7]}</p>}
        {valid&&data?.evidence&&<div style={{overflowWrap:'anywhere'}}>
            <p>{data.ms} ms · {data.trace?.map(s=>s.tool+' '+s.elapsed_ms+' ms').join(' → ')}</p>
            {!data.evidence.length&&<p>{t[8]}</p>}
            {data.links?.map(l=><p key={l.left+'-'+l.right}>#{l.left} ↔ #{l.right} · {t[11]} · {l.entities.join(', ')}</p>)}
            {data.evidence.map(e=><details key={e.chunk_id}><summary>#{e.chunk_id} · {e.filename}</summary><p>{e.excerpt}</p></details>)}
        </div>}
    </details>
}
