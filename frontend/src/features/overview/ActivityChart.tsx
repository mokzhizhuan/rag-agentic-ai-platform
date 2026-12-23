import { useState } from 'react';
import { i18n, ragText } from '../../ragLanguage';
import { axisTop, type Activity } from './activity';

/** Questions per day. Hover, tap or arrow keys read out a day; the table holds the same figures. */
export function ActivityChart({ activity }: { activity: Activity }) {
  const { days } = activity;
  const [active, setActive] = useState<number | null>(null);
  const top = axisTop(Math.max(...days.map(day => day.answered + day.failed)));
  const label = (date: Date) => date.toLocaleDateString(i18n.language === 'en' ? 'en-GB' : i18n.language, { day: 'numeric', month: 'short' });
  const every = Math.ceil(days.length / 7);
  const shown = active === null ? null : days[active];
  const move = (key: string) => {
    if (key === 'ArrowLeft') setActive(value => Math.max(0, (value ?? days.length) - 1));
    else if (key === 'ArrowRight') setActive(value => Math.min(days.length - 1, (value ?? -1) + 1));
    else if (key === 'Escape') setActive(null);
    else return false;
    return true;
  };
  return <figure className="dash-chart">
    <figcaption><span className="dash-key dash-key-ok">{ragText('Answered')}</span><span className="dash-key dash-key-bad">{ragText('Failed or stopped')}</span></figcaption>
    <div className="dash-plot">
      <div className="dash-axis" aria-hidden="true"><span>{top}</span><span>{top / 2}</span><span>0</span></div>
      <div className="dash-bars" role="group" tabIndex={0} aria-label={ragText('Questions per day. Use the arrow keys to read each day.')} onKeyDown={event => { if (move(event.key)) event.preventDefault(); }}
        onFocus={event => { if (event.target.matches(':focus-visible')) setActive(days.length - 1); }} onBlur={() => setActive(null)} onPointerLeave={() => setActive(null)}>
        {days.map((day, index) => <div key={day.date.getTime()} className="dash-day" data-active={index === active || undefined} onPointerEnter={() => setActive(index)} onPointerDown={() => setActive(index)}>
          <div className="dash-stack">{day.failed > 0 && <i className="dash-bad" style={{ height: `${day.failed / top * 100}%` }}/>}{day.answered > 0 && <i className="dash-ok" style={{ height: `${day.answered / top * 100}%` }}/>}</div>
          <span aria-hidden="true" data-minor={(days.length - 1 - index) % (every * 2) !== 0 || undefined}>{(days.length - 1 - index) % every === 0 ? label(day.date) : ''}</span>
        </div>)}
        {shown && active !== null && <div className="dash-tip" role="status" style={active < days.length / 2 ? { left: `${(active + 1) / days.length * 100}%` } : { right: `${(days.length - active) / days.length * 100}%` }}>
          <small>{label(shown.date)}</small><span className="dash-key dash-key-ok"><strong>{shown.answered}</strong> {ragText('Answered')}</span><span className="dash-key dash-key-bad"><strong>{shown.failed}</strong> {ragText('Failed or stopped')}</span></div>}
      </div>
    </div>
    <details className="dash-table"><summary>{ragText('Show as table')}</summary><div><table><thead><tr><th scope="col">{ragText('Day')}</th><th scope="col">{ragText('Answered')}</th><th scope="col">{ragText('Failed or stopped')}</th></tr></thead>
      <tbody>{[...days].reverse().map(day => <tr key={day.date.getTime()}><th scope="row">{label(day.date)}</th><td>{day.answered}</td><td>{day.failed}</td></tr>)}</tbody></table></div></details>
  </figure>;
}
