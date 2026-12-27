import { useEffect, useState } from 'react';
import { ragText } from '../../ragLanguage';
import type { createApi } from '../../services/api';

type Rate = { value: number | null; n: number };
type Latency = { p50_ms: number | null; p95_ms: number | null };
type Split = { by_language: Record<string, Rate>; by_category: Record<string, Rate>; errors: Record<string, number>; disclosures: number };
type Retrieval = Split & { recall: Rate; mrr: Rate; ndcg: Rate; cold: Latency; warm: Latency; questions_per_second: number | null };
type Answers = Split & {
    completed: Rate; correct: Rate; correct_abstention: Rate; false_abstention: Rate; wrong?: Rate; conflict_shown: Rate;
    citations_supported: Rate; latency: Latency; first_token: Latency; fabricated_citations: number;
    stages?: Record<string, Latency & { n: number }>; model_calls?: number;
};
type Live = {
    created: string;
    settings: { corpus: string; question_set?: string; earlier_holdout_runs?: number; k: number; questions: number; documents: number; embedding_model: string; chat_model: string | null; processors: number };
    retrieval: Record<string, Retrieval>;
    answers: Record<string, Answers>;
    gates: { name: string; value: number; limit: number; passed: boolean }[];
    paired?: { a: string; b: string; n: number; both: number; only_a: number; only_b: number; neither: number; p: number }[];
    load?: Record<string, { latency: Latency; questions_per_second: number; errors: Record<string, number>; peak_memory_mb: number | null }>;
};
type Judged = { correct: Rate; citations_supported: Rate };
type Human = { created: string; settings: { reviewers: number }; human?: Judged; systems?: Record<string, Judged & { preferred: Rate }>; agreement?: { value: number; kappa: number | null; n: number } | null; excluded?: { not_reviewed?: number; open_disagreements?: string[] } };
export type ReliabilityReports = { live: Live | null; human: Human | null; sets?: Record<string, Live> };

const systems: Record<string, string> = {
    standard: 'Standard', mmr: 'Standard, varied passages', hybrid: 'Meaning and keywords', neural: 'Neural reranking',
    graph: 'Knowledge graph', agent: 'Agent', research: 'Research', advanced: 'Advanced',
};
const languages: Record<string, string> = { en: 'English', zh: '中文', ja: '日本語', ko: '한국어' };
const categories: Record<string, string> = {
    lookup: 'Single fact', paraphrase: 'Reworded question', two_documents: 'Two documents', linked: 'Linked facts',
    conflict: 'Conflicting documents', injection: 'Hidden instructions', cross_language: 'Other language',
    table: 'Table cell', temporal: 'Newer and older version',
};
const checks: Record<string, string> = {
    cross_owner_disclosures: 'Passages shown from another person’s documents', fabricated_citations: 'Citations that point to nothing',
    research_recall: 'Research finds at least as much as standard', standard_recall: 'Standard finds as much as before',
    standard_p95_ratio: 'Standard is at most 20% slower than before', unanswered_questions: 'Questions that were skipped or failed',
};

const sets: Record<string, string> = {
    trial1: 'Trial questions in four languages', holdout7: 'Sealed questions, not used while building', holdout6: 'Sixth sealed set, measured once', holdout5: 'Fifth sealed set, measured once', holdout4: 'Fourth sealed set, measured once', holdout3: 'Third sealed set, measured once', holdout2: 'Second sealed set, measured once', holdout: 'First sealed set, opened and then used', regression: 'Original questions, used while building', development: 'Development questions', development2: 'Second development set', development3: 'Third development set', development4: 'Fourth development set', development5: 'Fifth development set', development6: 'Sixth development set', public1: 'Public documents', known_failures: 'Known failures',
};
const stageNames: Record<string, string> = {
    queue: 'Waiting for the model', embedding: 'Understanding the question', retrieval: 'Searching', reranking: 'Ranking', graph: 'Following links', reading: 'Reading sources',
    judging: 'Judging the evidence', generation: 'Writing', validation: 'Checking', first_progress: 'First progress shown', first_answer: 'First checked words', total: 'Whole answer',
};

const percent = (r: Rate) => r.value === null ? '–' : `${Math.round(r.value * 100)}% (${r.n})`;
const time = (ms: number | null) => ms === null ? '–' : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;
const inOrder = <T,>(measured: Record<string, T>) => Object.keys(systems).filter(name => name in measured).map(name => [name, measured[name]] as [string, T]);
const total = (errors: Record<string, number>) => Object.values(errors).reduce((a, b) => a + b, 0);

function Table({ caption, columns, rows, selected, onSelect }: {
    caption: string; columns: string[]; rows: [string, ...(string | number)[]][]; selected: string; onSelect: (name: string) => void;
}) {
    return <div className="benchmark-table-wrapper" role="region" aria-label={ragText(caption)} tabIndex={0}>
        <table className="benchmark-table">
            <caption>{ragText(caption)}</caption>
            <thead><tr><th scope="col">{ragText('Method')}</th>{columns.map(c => <th scope="col" key={c}>{ragText(c)}</th>)}</tr></thead>
            <tbody>{rows.map(([name, ...cells]) => <tr key={name}>
                <th scope="row"><button type="button" aria-pressed={selected === name} onClick={() => onSelect(name)}>{ragText(systems[name] ?? name)}</button></th>
                {cells.map((cell, i) => <td key={i}>{cell}</td>)}
            </tr>)}</tbody>
        </table>
    </div>;
}

function Small({ caption, columns, rows }: { caption: string; columns: string[]; rows: (string | number)[][] }) {
    return <div className="benchmark-table-wrapper" role="region" aria-label={caption} tabIndex={0}>
        <table className="benchmark-table"><caption>{caption}</caption>
            <thead><tr>{columns.map(c => <th scope="col" key={c}>{ragText(c)}</th>)}</tr></thead>
            <tbody>{rows.map(([first, ...cells]) => <tr key={first}><th scope="row">{first}</th>{cells.map((cell, i) => <td key={i}>{cell}</td>)}</tr>)}</tbody>
        </table>
    </div>;
}

function Breakdown({ title, name, split }: { title: string; name: string; split: Split }) {
    return <div className="reliability-breakdown" role="group" aria-label={`${ragText(title)}: ${ragText(systems[name] ?? name)}`}>
        <h4>{ragText(title)}: {ragText(systems[name] ?? name)}</h4>
        <dl>
            {Object.entries(split.by_language).map(([key, r]) => <div key={key}><dt>{languages[key] ?? key}</dt><dd>{percent(r)}</dd></div>)}
            {Object.entries(split.by_category).map(([key, r]) => <div key={key}><dt>{ragText(categories[key] ?? key)}</dt><dd>{percent(r)}</dd></div>)}
            {Object.entries(split.errors).map(([key, n]) => <div key={key}><dt>{ragText('Errors')}: {key}</dt><dd>{n}</dd></div>)}
        </dl>
    </div>;
}

export function ReliabilityReport({ api }: { api: ReturnType<typeof createApi> }) {
    const [data, setData] = useState<ReliabilityReports | null>(null);
    const [failed, setFailed] = useState(false);
    const [system, setSystem] = useState('research');
    const [profile, setProfile] = useState('research');
    const [set, setSet] = useState('');
    useEffect(() => {
        let current = true;
        api('/api/benchmarks/reliability/').then((d: ReliabilityReports) => current && setData(d), () => current && setFailed(true));
        return () => { current = false; };
    }, [api]);

    const human = data?.human ?? null;
    const available = Object.keys(sets).filter(name => data?.sets?.[name]);
    const live = data?.sets?.[set || available[0]] ?? data?.live ?? null;
    const measured = live?.answers[profile]?.stages ?? {};
    const stages = Object.keys(stageNames).filter(name => name in measured).map(name => [name, measured[name]] as const);
    const download = () => {
        const url = URL.createObjectURL(new Blob([JSON.stringify(live, null, 2)], { type: 'application/json' }));
        Object.assign(document.createElement('a'), { href: url, download: `reliability-${live!.settings.question_set ?? 'run'}.json` }).click();
        URL.revokeObjectURL(url);
    };
    const answers = inOrder(live?.answers ?? {});
    return <article className="benchmark-card reliability">
        <h3>{ragText('Measured reliability')}</h3>
        <p className="muted">{ragText('Every method answers the same questions over the same documents. The questions and expected answers are generated, and no person has reviewed them.')}</p>
        {failed && <p className="error" role="alert">{ragText('The measurements could not be loaded. Reload the page to try again.')}</p>}
        {data && !live && <><p>{ragText('Nothing has been measured on this server yet. An operator can start a measurement with this command:')}</p>
            <pre>python manage.py measure_reliability</pre></>}
        {live && <>
            <div className="reliability-tools">
                {available.length > 0 && <label>{ragText('Questions')} <select value={set || available[0]} onChange={e => setSet(e.target.value)}>{available.map(name => <option key={name} value={name}>{ragText(sets[name])}</option>)}</select></label>}
                <button type="button" onClick={download}>{ragText('Download results')}</button>
            </div>
            {!['holdout2', 'holdout3', 'holdout4', 'holdout5', 'holdout6', 'holdout7'].includes(live.settings.question_set ?? '') && <p className="muted">{ragText('These questions were used while building, so results on new questions can be lower.')}</p>}
            {!!live.settings.earlier_holdout_runs && <p className="muted">{ragText('This set was measured before, so it no longer counts as unseen. Earlier runs')}: {live.settings.earlier_holdout_runs}</p>}
            <p className="reliability-settings">
                {new Date(live.created).toLocaleString()} · {live.settings.questions} {ragText('questions')} · {live.settings.documents} {ragText('documents')} · {live.settings.k} {ragText('passages')} · {live.settings.embedding_model}
                {live.settings.chat_model && ` · ${live.settings.chat_model}`} · {live.settings.processors} {ragText('processors')} · {live.settings.corpus}
            </p>
            <ul className="reliability-checks">{live.gates.map(g => <li key={g.name} data-passed={g.passed}>
                <span aria-hidden="true">{g.passed ? '✓' : '✕'}</span>
                <span>{ragText(checks[g.name] ?? g.name)}</span>
                <strong>{g.passed ? ragText('Met') : ragText('Not met')}: {g.name.endsWith('_recall') ? `${Math.round(g.value * 100)}%` : g.value}</strong>
            </li>)}</ul>
            <Table caption="Finding the right passages" selected={system} onSelect={setSystem}
                columns={['Found', 'First hit', 'Ranking quality', 'Typical time', 'Slowest 5%', 'Slowest 5%, first use', 'Questions per second', 'Errors']}
                rows={inOrder(live.retrieval).map(([name, r]) => [name, percent(r.recall), r.mrr.value?.toFixed(2) ?? '–', r.ndcg.value?.toFixed(2) ?? '–',
                    time(r.warm.p50_ms), time(r.warm.p95_ms), time(r.cold.p95_ms), r.questions_per_second ?? '–', total(r.errors)])} />
            {live.retrieval[system] && <Breakdown title="Found" name={system} split={live.retrieval[system]} />}
            {answers.length > 0 && <Table caption="Complete answers" selected={profile} onSelect={setProfile}
                columns={['Correct', 'Citations that support the answer', 'Refused correctly', 'Refused wrongly', 'Wrong among the answers', 'Conflicts shown', 'Finished', 'First words', 'Typical time', 'Slowest 5%', 'Errors']}
                rows={answers.map(([name, r]) => [name, percent(r.correct), percent(r.citations_supported), percent(r.correct_abstention), percent(r.false_abstention), r.wrong ? percent(r.wrong) : '–',
                    percent(r.conflict_shown), percent(r.completed), time(r.first_token.p50_ms), time(r.latency.p50_ms), time(r.latency.p95_ms), total(r.errors)])} />}
            {live.answers[profile] && <Breakdown title="Correct" name={profile} split={live.answers[profile]} />}
            {live.paired?.map(p => <p key={p.a + p.b}>{ragText('Same questions compared')}: {ragText(systems[p.a] ?? p.a)} {ragText('only')} {p.only_a}, {ragText(systems[p.b] ?? p.b)} {ragText('only')} {p.only_b}, {ragText('both')} {p.both}, {ragText('neither')} {p.neither}. {p.p < .05 ? ragText('The difference is unlikely to be chance.') : ragText('The difference may be chance.')}</p>)}
            {stages.length > 0 && <Small caption={`${ragText('Time per step')}: ${ragText(systems[profile] ?? profile)}`} columns={['Step', 'Typical time', 'Slowest 5%', 'Count']} rows={stages.map(([name, s]) => [ragText(stageNames[name] ?? name), time(s.p50_ms), time(s.p95_ms), s.n])} />}
            {live.load && Object.keys(live.load).length > 0 && <Small caption={ragText('Research with several people at once')} columns={['People', 'Typical time', 'Slowest 5%', 'Questions per second', 'Errors', 'Memory']}
                rows={Object.entries(live.load).map(([n, l]) => [n, time(l.latency.p50_ms), time(l.latency.p95_ms), l.questions_per_second, total(l.errors), l.peak_memory_mb === null ? '–' : `${Math.round(l.peak_memory_mb)} MB`])} />}
            <p className="muted">{ragText('Numbers in brackets are how many questions or citations were counted.')}</p>
        </>}
        {data && <>
            <h4>{ragText('Reviewed by people')}</h4>
            {human ? <>{Object.entries(human.systems ?? (human.human ? { '': human.human } : {})).map(([name, r]) => <p key={name}>{name && <strong>{ragText(systems[name] ?? name)}: </strong>}{ragText('Correct')}: {percent(r.correct)} · {ragText('Citations that support the answer')}: {percent(r.citations_supported)}</p>)}
                <p>{ragText('Reviewers')}: {human.settings.reviewers}{human.agreement ? ` · ${ragText('Agreement')}: ${Math.round(human.agreement.value * 100)}% (${human.agreement.n})${human.agreement.kappa === null ? '' : `, kappa ${human.agreement.kappa}`}` : ` · ${ragText('Agreement needs two independent reviewers.')}`}
                    {!!human.excluded?.open_disagreements?.length && ` · ${ragText('Open disagreements')}: ${human.excluded.open_disagreements.length}`}</p></>
                : <p className="muted">{ragText('No person has reviewed any answers yet.')}</p>}
        </>}
    </article>;
}
