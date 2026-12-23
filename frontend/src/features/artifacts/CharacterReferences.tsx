import { ragText } from './../../ragLanguage';
import type { Workspace } from '../../hooks/useWorkspace';
export function CharacterReferences({ workspace }: {
    workspace: Workspace;
}) {
    const { 
        artifactBusy, 
        artifactFiles, 
        characterBusy, 
        characterLock, 
        characters, 
        deleteCharacter, 
        newCharacterDescription, 
        newCharacterImage, 
        newCharacterName, 
        presetWeights, 
        referenceHandling, 
        referencePreset, 
        saveCharacter, 
        selectedCharacter, 
        setCharacterLock, 
        setNewCharacterDescription, 
        setNewCharacterImage, 
        setNewCharacterName, 
        setReferenceHandling, 
        setReferencePreset, 
        setReferenceWeights, 
        setSelectedCharacter 
    } = workspace;
    return (<div style={{ marginTop: 12, padding: 14, background: 'var(--raised)', border: '1px solid var(--line)', borderRadius: 9 }}>
            <strong>{ragText("Blended image & video references")}</strong>
            <p className="muted">{ragText("Identity, visual style, composition and scene are used together. Adjust the blend, or leave the Balanced preset.")}</p>
            <div className="action" style={{ marginTop: 10, flexWrap: 'wrap' }}>
              <label>{ragText("Guidance preset")} <select value={referencePreset} onChange={e => { const val = e.target.value as typeof referencePreset; setReferencePreset(val); setReferenceWeights(artifactFiles.map(() => ({ ...presetWeights[val] }))); }}>
                <option value="balanced">{ragText("Balanced (default)")}</option>
              <option value="identity">{ragText("Identity priority")}</option>
              <option value="style">{ragText("Style priority")}</option>
              <option value="creative">{ragText("Creative freedom")}</option>
              </select>
          </label>
              <label>{ragText("New reference handling")} <select value={referenceHandling} onChange={e => setReferenceHandling(e.target.value)}>
                <option value="temporary">{ragText("Use this generation only")}</option>
              <option value="combine">{ragText("Combine with saved character")}</option>
              <option value="replace">{ragText("Replace anchor for this generation")}</option>
              <option value="new">{ragText("Different character / ignore saved identity")}</option>
              </select>
          </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
            <input type="checkbox" checked={characterLock} onChange={e => setCharacterLock(e.target.checked)}/> {ragText("Prioritize identity consistency")}</label>
            </div>
            {artifactFiles.filter(f => /\.(png|jpg|jpeg|webp)$/i.test(f.name)).length > 0 && <p className="muted">{ragText("Set separate identity, style, composition and scene emphasis for each image under Attachments below.")}</p>}
            <p className="muted" style={{ margin: '8px 0' }}>{ragText("All four roles are active together. The identity toggle prioritizes character continuity when appropriate; your prompt can still change outfit, pose and background. Motion MP4 uses FFmpeg camera movement from still images.")}</p>
            <label>{ragText("Saved character")} <select disabled={artifactBusy} value={selectedCharacter} onChange={e => setSelectedCharacter(e.target.value)}>
              <option value="">{ragText("None — use uploaded references")}</option>
            {characters.map(c => <option key={c.id} value={String(c.id)}>{c.name}</option>)}
            </select>
        </label>
            {selectedCharacter && <button type="button" style={{ marginLeft: 10 }} disabled={characterBusy} onClick={() => void deleteCharacter(Number(selectedCharacter))}>{ragText("Delete selected profile")}</button>}
            <details style={{ marginTop: 10 }}>
          <summary>{ragText("Save a new character profile")}</summary>
              <div style={{ display: 'grid', gap: 8, marginTop: 10 }}>
                <input aria-label={ragText("Character name")} value={newCharacterName} maxLength={100} placeholder={ragText("Character name (e.g. Firefly)")} onChange={e => setNewCharacterName(e.target.value)}/>
                <textarea aria-label={ragText("Character description")} rows={3} maxLength={1800} placeholder={ragText("Identity notes: hair, eyes, outfit, accessories...")} value={newCharacterDescription} onChange={e => setNewCharacterDescription(e.target.value)}/>
                <label>{ragText("Character image (PNG/JPG/WebP, up to 8MB)")} <input type="file" accept=".png,.jpg,.jpeg,.webp" onChange={e => setNewCharacterImage(e.target.files?.[0] || null)}/>
            </label>
                <button type="button" disabled={!newCharacterName.trim() || !newCharacterImage || characterBusy} onClick={() => void saveCharacter()}>{characterBusy ? ragText("Saving...") : ragText("Save character anchor")}</button>
              </div>
            </details>
          </div>);
}
