import { ragText } from './../../ragLanguage';
import {useEffect, useRef, useState} from 'react'
import {useRagLanguage} from '../../ragLanguage'
import type {Workspace} from '../../hooks/useWorkspace'

const labels = {
    en: {
        research:'Research (split, compare, verify)', conflict:'Your documents disagree. Both statements are shown.', unanswered:'Not found in your documents', withdrawn:'Access to a source changed, so the answer was withheld', years:'These years may explain it', value:'different values', unit:'different units', date:'different dates', negation:'one says the opposite', entailed:'Paraphrase checked by a calibrated local model',
        title:'AI search', docs:'Select 1–20 ready documents', question:'Question', run:'Search', running:'Searching…', stop:'Stop',
        ml:'Neural search', graph:'Connected evidence', agent:'Research agent', answer:'Write a cited answer',
        error:'Search failed. Check the documents and local model.', none:'No evidence found.', confidence:'Confidence', path:'Reached through',
        budget:'Daily model budget reached.', withheld:'Passages kept from the model because they look like instructions',
        metrics:'Last 7 days', runs:'Runs', load:'Show metrics', empty:'No searches recorded yet.', mode:'Mode', p95:'P95',
        answered:'Answer verified against its sources', excerpt:'Exact source excerpt', abstained:'Not enough evidence to answer',
        no_evidence:'No relevant evidence', evidence:'Evidence only', timeout:'Time limit reached', cancelled:'Cancelled',
    },
    'zh-CN': {
        research:'研究（拆分、比较、核实）', conflict:'您的文档内容相互矛盾，以下同时列出双方的说法。', unanswered:'文档中未找到', withdrawn:'来源的访问权限已变化，因此未显示回答', years:'可能与以下年份有关', value:'数值不同', unit:'单位不同', date:'日期不同', negation:'说法相反', entailed:'改写内容已由校准的本地模型核对',
        title:'AI 搜索', docs:'选择 1–20 份已就绪文档', question:'问题', run:'搜索', running:'搜索中…', stop:'停止',
        ml:'神经搜索', graph:'关联证据', agent:'研究代理', answer:'撰写带引用的回答',
        error:'搜索失败。请检查文档和本地模型。', none:'未找到证据。', confidence:'置信度', path:'关联路径',
        budget:'已达到每日模型预算。', withheld:'疑似包含指令而未提供给模型的段落',
        metrics:'最近 7 天', runs:'次数', load:'显示指标', empty:'尚无搜索记录。', mode:'模式', p95:'P95',
        answered:'回答已与来源核对', excerpt:'来源原文摘录', abstained:'证据不足，无法回答',
        no_evidence:'没有相关证据', evidence:'仅显示证据', timeout:'已超时', cancelled:'已取消',
    },
    ja: {
        research:'リサーチ（分割・比較・検証）', conflict:'文書の記載が食い違っています。両方を示します。', unanswered:'文書内に見つかりませんでした', withdrawn:'出典へのアクセスが変わったため、回答を表示しません', years:'次の年が関係している可能性があります', value:'値が異なります', unit:'単位が異なります', date:'日付が異なります', negation:'内容が反対です', entailed:'言い換えは調整済みのローカルモデルで確認済み',
        title:'AI 検索', docs:'準備済みの文書を1～20件選択', question:'質問', run:'検索', running:'検索中…', stop:'停止',
        ml:'ニューラル検索', graph:'関連する根拠', agent:'調査エージェント', answer:'引用付きの回答を作成',
        error:'検索に失敗しました。文書とローカルモデルを確認してください。', none:'根拠が見つかりません。', confidence:'信頼度', path:'経路',
        budget:'1日のモデル予算に達しました。', withheld:'指示文の疑いがあるためモデルに渡していない文章',
        metrics:'過去7日間', runs:'回数', load:'指標を表示', empty:'検索の記録はまだありません。', mode:'モード', p95:'P95',
        answered:'出典と照合済みの回答', excerpt:'出典の原文', abstained:'根拠不足のため回答できません',
        no_evidence:'関連する根拠なし', evidence:'根拠のみ', timeout:'時間切れ', cancelled:'キャンセル済み',
    },
    ko: {
        research:'리서치(분할·비교·검증)', conflict:'문서의 내용이 서로 다릅니다. 두 내용을 모두 표시합니다.', unanswered:'문서에서 찾지 못함', withdrawn:'출처 접근 권한이 바뀌어 답변을 표시하지 않습니다', years:'다음 연도와 관련이 있을 수 있습니다', value:'값이 다름', unit:'단위가 다름', date:'날짜가 다름', negation:'내용이 반대임', entailed:'바꿔 쓴 내용은 보정된 로컬 모델로 확인함',
        title:'AI 검색', docs:'준비된 문서 1~20개 선택', question:'질문', run:'검색', running:'검색 중…', stop:'중지',
        ml:'신경망 검색', graph:'연결된 근거', agent:'연구 에이전트', answer:'인용이 있는 답변 작성',
        error:'검색에 실패했습니다. 문서와 로컬 모델을 확인하세요.', none:'근거를 찾지 못했습니다.', confidence:'신뢰도', path:'연결 경로',
        budget:'일일 모델 예산에 도달했습니다.', withheld:'지시문으로 의심되어 모델에 전달하지 않은 문단',
        metrics:'최근 7일', runs:'횟수', load:'지표 보기', empty:'검색 기록이 없습니다.', mode:'모드', p95:'P95',
        answered:'출처와 대조한 답변', excerpt:'출처 원문 발췌', abstained:'근거가 부족하여 답변할 수 없음',
        no_evidence:'관련 근거 없음', evidence:'근거만 표시', timeout:'시간 초과', cancelled:'취소됨',
    },
}
const modes = ['ml','graph','agent','research'] as const
type Mode = typeof modes[number]
type Status = 'answered'|'conflict'|'withdrawn'|'excerpt'|'abstained'|'no_evidence'|'evidence'|'timeout'|'cancelled'
type Result = {
    mode:Mode; confidence:number; status?:Status; answer?:string|null; withheld?:number
    unanswered?:string[]; verification?:string
    reasons?:{question:string;reason:string}[]; older?:string[]
    conflicts?:{kind:'value'|'unit'|'date'|'negation';years:string[];statements:{chunk_id:number;filename:string;text:string}[]}[]
    evidence:{chunk_id:number;filename:string;page:number|null;excerpt:string;score:number;path?:{chunk_id:number;entity:string}[]}[]
    citations?:{citation_id:number;chunk_id:number;filename:string}[]
    trace?:{step:string;elapsed_ms:number}[]; timings?:Record<string,number>
    model?:{route:string|null;input_tokens:number;output_tokens:number;budget_reached:boolean}
}
type Metrics = {modes:Record<string,{runs:number;timed_runs:number;p50_ms:number;p95_ms:number;mean_confidence:number;statuses:Record<string,number>;reasons?:Record<string,number>;stopped_after?:Record<string,number>;stages:Record<string,{p50_ms:number;p95_ms:number;n:number}>}>}
const why:Record<string,string>={unchecked:'The local model did not answer',not_current:'Stated only for another time',subject_missing:'Your documents do not mention this',attribute_missing:'Mentioned, but this detail is not stated',broken_link:'The document that completes the link is missing',ambiguous:'More than one match is possible',uncertain:'A scanned value could not be read reliably'}
const modeNames:Record<string,string>={assistant:'AI Assistant',background:'Background research'};
const stopNames:Record<string,string>={start:'Start',plan:'Understanding the question',retrieve:'Searching',grade:'Checking',read:'Reading sources',compare:'Checking',generate:'Writing',verify:'Checking'};
const stageNames:Record<string,string>={queue:'Waiting for the model',embedding:'Understanding the question',retrieval:'Searching',reranking:'Ranking',graph:'Following links',reading:'Reading sources',judging:'Judging the evidence',generation:'Writing',validation:'Checking',first_progress:'First progress shown',first_answer:'First checked words',total:'Whole answer'}

export function AiSearchPanel({workspace}:{workspace:Workspace}) {
    const t=labels[useRagLanguage()]
    const [question,setQuestion]=useState('')
    const [ids,setIds]=useState<number[]>([])
    const [mode,setMode]=useState<Mode>('ml')
    const [answer,setAnswer]=useState(false)
    const [busy,setBusy]=useState(false)
    const [error,setError]=useState(false)
    const [result,setResult]=useState<Result>()
    const [metrics,setMetrics]=useState<Metrics>()
    const active=useRef<AbortController|null>(null)
    useEffect(()=>()=>active.current?.abort(),[])
    const answering=mode==='agent'||mode==='research'
    const ready=workspace.docs.filter(d=>d.status==='ready')
    const valid=ids.length>0 && ids.length<=20 && ids.every(id=>ready.some(d=>d.id===id)) && question.trim().length>1

    async function request<T>(path:string,done:(value:T)=>void,body?:object) {
        active.current?.abort()
        const controller=new AbortController(); active.current=controller
        setBusy(true); setError(false)
        try {
            const value=await workspace.api(path,{signal:controller.signal,...(body?{
                method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})})
            if(active.current===controller) done(value as T)
        } catch { if(active.current===controller && !controller.signal.aborted) setError(true) }
        finally { if(active.current===controller) setBusy(false) }
    }
    function search() {
        setResult(undefined)
        void request<Result>('/api/knowledge/ai-search/',setResult,
            {question:question.trim(),ids,mode,...(answering&&answer?{answer:true}:{})})
    }
    const steps=result?.trace?.map(s=>`${s.step} ${Math.round(s.elapsed_ms)} ms`)
        ?? Object.entries(result?.timings??{}).map(([name,ms])=>`${name} ${Math.round(ms)} ms`)
    return <details style={{marginBlock:20}}>
        <summary style={{cursor:'pointer',fontWeight:700}}>{t.title}</summary>
        <fieldset disabled={busy} style={{minWidth:0,display:'grid',gap:12,border:0}}>
            <select aria-label={t.mode} value={mode} onChange={e=>{setMode(e.target.value as Mode);setResult(undefined)}}>
                {modes.map(m=><option key={m} value={m}>{t[m]}</option>)}
            </select>
            {answering&&<label><input type="checkbox" checked={answer} onChange={e=>setAnswer(e.target.checked)}/> {t.answer}</label>}
            <div role="group" aria-label={t.docs} style={{maxHeight:160,overflow:'auto'}}>{t.docs}
                {ready.map(d=><label key={d.id} style={{display:'block'}}>
                    <input type="checkbox" checked={ids.includes(d.id)}
                        onChange={e=>{setResult(undefined);setIds(e.target.checked?[...ids,d.id]:ids.filter(i=>i!==d.id))}}/> {d.filename}</label>)}
            </div>
            <input placeholder={t.question} aria-label={t.question} maxLength={1000} value={question}
                onChange={e=>setQuestion(e.target.value)}
                onKeyDown={e=>{if(e.key==='Enter'&&!e.nativeEvent.isComposing&&valid&&!busy)search()}}/>
            <button type="button" disabled={!valid} onClick={search}>{t.run}</button>
        </fieldset>
        {busy&&<p role="status">{t.running} <button type="button" onClick={()=>{active.current?.abort();setBusy(false)}}>{t.stop}</button></p>}
        {error&&<p role="alert">{t.error}</p>}
        {result&&<div data-testid="ai-search-result" aria-live="polite" style={{overflowWrap:'anywhere'}}>
            {result.status&&<p><strong>{t[result.status]}</strong></p>}
            {result.answer&&['answered','excerpt','conflict'].includes(result.status??'')&&<p style={{whiteSpace:'pre-wrap'}}>{result.answer}</p>}
            {result.verification==='entailed'&&<p>{t.entailed}</p>}
            {result.conflicts?.map((c,i)=><section key={i} style={{borderInlineStart:'3px solid var(--warn-ink, var(--line-strong))',paddingInlineStart:12,marginBlock:12}}>
                <strong>{t.conflict} ({t[c.kind]})</strong>
                {c.statements.map(s=><p key={s.chunk_id}>{s.filename}: {s.text}</p>)}
                {c.years.length>0&&<p>{t.years}: {c.years.join(', ')}</p>}</section>)}
            {!!result.reasons?.length&&<ul>{result.reasons.map((r,i)=><li key={i}>{r.question}: {ragText(why[r.reason]??r.reason)}</li>)}</ul>}
            {!!result.unanswered?.length&&!result.reasons?.length&&<p>{t.unanswered}: {result.unanswered.join('; ')}</p>}
            {result.citations?.map(c=><p key={c.citation_id}>[{c.citation_id}] {c.filename} · #{c.chunk_id}</p>)}
            {result.model?.budget_reached&&<p role="alert">{t.budget}</p>}
            {!!result.withheld&&<p>{t.withheld}: {result.withheld}</p>}
            <p>{t.confidence} {Math.round(100*result.confidence)}% · {steps.join(' → ')}</p>
            {!result.evidence.length&&<p>{t.none}</p>}
            {result.evidence.map(e=><details key={e.chunk_id}>
                <summary>#{e.chunk_id} · {e.filename}{e.page?` · p. ${e.page}`:''} · {Math.round(100*e.score)}%</summary>
                {!!e.path?.length&&<p>{t.path}: {e.path.map(s=>`#${s.chunk_id} (${s.entity})`).join(' → ')} → #{e.chunk_id}</p>}
                <p style={{whiteSpace:'pre-wrap'}}>{e.excerpt}</p></details>)}
        </div>}
        <p><button type="button" disabled={busy} onClick={()=>void request<Metrics>('/api/knowledge/ai-metrics/',setMetrics)}>{t.load}</button></p>
        {metrics&&(Object.keys(metrics.modes).length?<div style={{overflowX:'auto'}}><table style={{width:'100%'}}>
            <caption>{t.metrics}</caption>
            <thead><tr>{[t.mode,t.runs,ragText('Typical'),t.p95,t.confidence].map(h=><th key={h}>{h}</th>)}</tr></thead>
            <tbody>{Object.entries(metrics.modes).map(([name,row])=><tr key={name}>
                <th>{t[name as Mode]??ragText(modeNames[name]??name)}</th><td>{row.runs}</td><td>{Math.round(row.p50_ms)} {ragText("ms")}</td><td>{Math.round(row.p95_ms)} {ragText("ms")}</td>
                <td>{Math.round(100*row.mean_confidence)}%</td></tr>)}</tbody></table>
            {Object.entries(metrics.modes).filter(([,row])=>Object.keys(row.stages).length).map(([name,row])=><details key={name}><summary>{t[name as Mode]??ragText(modeNames[name]??name)}: {ragText('Time per step')} ({row.timed_runs})</summary>
                <table style={{width:'100%'}}><thead><tr>{['Step','Typical','Slowest 5%','Count'].map(h=><th key={h} scope="col">{ragText(h)}</th>)}</tr></thead>
                <tbody>{Object.keys(stageNames).filter(stage=>stage in row.stages).map(stage=>[stage,row.stages[stage]] as const).map(([stage,v])=><tr key={stage}><th scope="row">{ragText(stageNames[stage]??stage)}</th><td>{v.p50_ms} {ragText('ms')}</td><td>{v.p95_ms} {ragText('ms')}</td><td>{v.n}</td></tr>)}</tbody></table>
                {Object.entries(row.reasons??{}).length>0&&<p>{ragText('No answer because')}: {Object.entries(row.reasons??{}).map(([k,n])=>`${ragText(why[k]??k)} (${n})`).join(' ')}</p>}
                {Object.entries(row.stopped_after??{}).length>0&&<p>{ragText('Stopped after')}: {Object.entries(row.stopped_after??{}).map(([k,n])=>`${ragText(stopNames[k]??k)}: ${n}`).join(' · ')}</p>}
                <p>{Object.entries(row.statuses).map(([k,n])=>`${t[k as Status]??k}: ${n}`).join(' · ')}</p></details>)}</div>:<p>{t.empty}</p>)}
    </details>
}
