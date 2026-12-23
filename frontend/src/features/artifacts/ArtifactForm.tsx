import { ragDisplay } from '../../ragLanguage';
import { ragText } from './../../ragLanguage';
import type { Workspace } from '../../hooks/useWorkspace';
import { artifactHostedTextOptions, type ArtifactTextProvider } from '../../services/textProviders';
import { CharacterReferences } from './CharacterReferences';
import { ArtifactAttachments } from './ArtifactAttachments';
import { GenerationJobs } from './GenerationJobs';
export function ArtifactForm({ workspace }: {
    workspace: Workspace;
}) {
    const { 
        artifactBusy, 
        artifactFormat,
        artifactFilename,
        setArtifactFilename,
        artifactPrompt, 
        artifactStatus, 
        generateArtifact, 
        generationSubmissionError,
        artifactProvider,
        setArtifactFormat, 
        setArtifactPrompt, 
        setArtifactProvider,
        setVideoDuration, 
        videoDuration 
    } = workspace;
    return (<article className="rag-create-form">
        <h3>{ragText("Create something new")}</h3>
          <div className="action r7-artifact-selectors">
          <label>{ragText("AI Provider")} <select value={artifactProvider} disabled={artifactBusy} onChange={e => setArtifactProvider(e.target.value as ArtifactTextProvider)}>
              <option value="ollama">Ollama</option>
              <option value="openai">OpenAI</option>
              {artifactHostedTextOptions.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
            </select>
          </label>
          <label>{ragText("File format")} <select value={artifactFormat} disabled={artifactBusy} onChange={e => setArtifactFormat(e.target.value)}>{[{ v: 'auto', t: 'Auto select' }, { v: 'python', t: 'Python .py' }, { v: 'typescript', t: 'React/TSX' }, { v: 'javascript', t: 'JavaScript' }, { v: 'html', t: 'HTML' }, { v: 'css', t: 'CSS' }, { v: 'sql', t: 'SQL' }, { v: 'json', t: 'JSON' }, { v: 'yaml', t: 'YAML' }, { v: 'markdown', t: 'Markdown' }, { v: 'text', t: 'Plain Text .txt' }, { v: 'excel', t: 'Excel .xlsx' }, { v: 'csv', t: 'CSV' }, { v: 'word', t: 'Word .docx' }, { v: 'pdf', t: 'PDF' }, { v: 'powerpoint', t: 'PowerPoint' }, { v: 'zip', t: 'ZIP Project .zip' }, { v: 'image', t: 'Image .png' }, { v: 'video_clip', t: 'Motion Clip .mp4' }, { v: 'video_reel', t: 'Auto Reel .mp4' }].map(x => <option key={x.v} value={x.v}>{ragText(String(x.t ?? ""))}</option>)}</select>
          </label>
        </div>
          <div className="artifact-name-field">
            <label htmlFor="artifact-filename">{ragText("Filename (optional)")}</label>
            <input id="artifact-filename" value={artifactFilename} maxLength={160}
              disabled={artifactBusy} onChange={e => setArtifactFilename(e.target.value)}
              aria-describedby="artifact-filename-help" placeholder="project-cedar-report.txt"/>
            <small id="artifact-filename-help">{ragText("Leave blank for a descriptive name. Auto select uses the filename extension when supplied; otherwise the extension must match the selected format.")}</small>
          </div>
          {(artifactFormat === 'video_clip' || artifactFormat === 'video_reel') && <div style={{ marginTop: 12, padding: 10, background: 'var(--raised)', borderRadius: 8 }}>
            <label>{ragText("Duration")} <select value={(artifactFormat === 'video_clip' ? ['5', '8', '10', '15'] : ['30', '60']).includes(videoDuration) ? videoDuration : (artifactFormat === 'video_clip' ? '8' : '30')} onChange={e => setVideoDuration(e.target.value)}>{(artifactFormat === 'video_clip' ? ['5', '8', '10', '15'] : ['30', '60']).map(n => <option key={n} value={n}>{n} {ragText("seconds")}</option>)}</select>
          </label>
            <p className="muted">{ragText("Creates a silent MP4 from up to 3 uploaded still images, with slow camera motion. Without images, OpenAI can generate one still first. This is video assembly, not native motion generation.")}</p>
          </div>}
          {(['image', 'video_clip', 'video_reel'].includes(artifactFormat)) && (<CharacterReferences workspace={workspace}/>)}
          <label htmlFor="artifact-prompt" style={{ display: 'block', fontWeight: 600, marginTop: 14, marginBottom: 7 }}>{ragText("Describe what you want to create")}</label>
          <textarea id="artifact-prompt" aria-label={ragText("File generation prompt")} rows={6} maxLength={2500} style={{ display: 'block', boxSizing: 'border-box', width: '100%', minWidth: 0, minHeight: 144, padding: 14, fontSize: 15, lineHeight: 1.55, resize: 'vertical', border: '1px solid var(--line)', borderRadius: 8, fontFamily: 'inherit' }} value={artifactPrompt} onChange={e => setArtifactPrompt(e.target.value)} placeholder={ragText("Describe the file you want to create, its content, purpose, layout, functionality, or visual style. You can attach documents, reference images, audio or short videos below...")}/>
          <div style={{ textAlign: 'right', fontSize: 12, color: 'var(--ink-2)', marginTop: 4 }}>{artifactPrompt.length}{ragText("/2500 characters")}</div>
          <ArtifactAttachments workspace={workspace}/>
          <div className="action">
          <button className="primary" disabled={artifactBusy || artifactPrompt.trim().length < 5} onClick={() => void generateArtifact()}>{artifactBusy ? ragText('Generating...') : ragText('Generate file')}</button>
          {generationSubmissionError
            ? <span role="alert">{generationSubmissionError}</span>
            : <span className="muted" role="status">{ragDisplay(artifactStatus)}</span>}
        </div>
          <small>{ragText("Generated code is not executed. Review and test generated files before use.")}</small>
          <GenerationJobs workspace={workspace}/>

        </article>);
}
