import { useEffect, useMemo, useRef, useState } from 'react';
import { ragText } from '../../ragLanguage';
import { Icon } from './Icon';

export type Command = { id: string; label: string; group: string; icon: string; run: () => void };

/** Jump to a page or conversation from the keyboard. */
export function CommandMenu({ commands, onClose }: { commands: Command[]; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState('');
  const [position, setPosition] = useState(0);
  useEffect(() => { const node = dialog.current; node?.showModal(); return () => node?.close(); }, []);
  const found = useMemo(() => {
    const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return commands.filter(command => words.every(word => command.label.toLowerCase().includes(word))).slice(0, 12);
  }, [commands, query]);
  const current = Math.min(position, Math.max(0, found.length - 1));
  const run = (command?: Command) => { if (command) { onClose(); command.run(); } };
  return <dialog ref={dialog} className="app-command" aria-label={ragText('Search the workspace')} onClose={() => { if (!dialog.current?.open) onClose(); }}
    onClick={event => { if (event.target === dialog.current) onClose(); }}>
    <input autoFocus type="search" role="combobox" aria-expanded="true" aria-controls="app-command-list" aria-activedescendant={found[current] && `command-${found[current].id}`}
      aria-label={ragText('Search the workspace')} placeholder={ragText('Go to a page or conversation')} value={query}
      onChange={event => { setQuery(event.target.value); setPosition(0); }}
      onKeyDown={event => {
        if (event.nativeEvent.isComposing) return;
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
          event.preventDefault();
          setPosition((current + (event.key === 'ArrowDown' ? 1 : found.length - 1)) % Math.max(1, found.length));
        } else if (event.key === 'Enter') { event.preventDefault(); run(found[current]); }
      }}/>
    <div id="app-command-list" role="listbox" aria-label={ragText('Results')}>
      {found.map((command, index) => <div key={command.id} id={`command-${command.id}`} role="option" aria-selected={index === current}
        onMouseMove={() => setPosition(index)} onClick={() => run(command)}>
        <Icon path={command.icon}/><span>{command.label}</span><small>{command.group}</small>
      </div>)}
      {!found.length && <p>{ragText('Nothing matches. Try a page name or a conversation title.')}</p>}
    </div>
  </dialog>;
}
