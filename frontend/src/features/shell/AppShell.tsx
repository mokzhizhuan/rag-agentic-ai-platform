import { useEffect, useState, type ReactNode } from 'react';
import type Keycloak from 'keycloak-js';
import { LanguageMenu, ragText } from '../../ragLanguage';
import { permitsPage, type RbacProfile } from '../../services/rbacCandidate';
import type { Page } from '../../services/routes';
import { pathForPage } from '../../services/routes';
import { readTheme, saveTheme, type Theme } from '../../theme';
import { workspaceName } from '../../workspace';
import { CommandMenu, type Command } from './CommandMenu';
import { ConnectionNotice } from './ConnectionNotice';
import { Icon } from './Icon';
import { navigation } from './navigation';
import './appShell.css';

const mac = /Mac|iPhone|iPad/.test(navigator.platform);

export function AppShell({ keycloak, profile, page, navigate, commands, onRecovered, children }: {
  keycloak: Keycloak; profile: RbacProfile; page: Page; navigate: (page: Page) => void;
  commands: Command[]; onRecovered: () => void; children: ReactNode;
}) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [searching, setSearching] = useState(false);
  const [theme, setTheme] = useState<Theme>(readTheme);
  const [collapsed, setCollapsed] = useState(() => { try { return localStorage.getItem('rag.ui.navCollapsed') === '1'; } catch { return false; } });
  useEffect(() => { try { localStorage.setItem('rag.ui.navCollapsed', collapsed ? '1' : '0'); } catch { /* optional preference */ } }, [collapsed]);
  useEffect(() => {
    const keys = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && !event.shiftKey && !event.altKey && event.key.toLowerCase() === 'k') { event.preventDefault(); setSearching(true); }
      if (event.key === 'Escape') setMenuOpen(false);
    };
    window.addEventListener('keydown', keys);
    return () => window.removeEventListener('keydown', keys);
  }, []);
  const name = String(keycloak.tokenParsed?.preferred_username || ragText('Account'));
  const groups = navigation.map(group => ({ ...group, items: group.items.filter(item => permitsPage(profile, item.page)) })).filter(group => group.items.length);
  const pages: Command[] = groups.flatMap(group => group.items.map(item => ({ id: item.page, label: ragText(item.label), group: ragText(group.label), icon: item.icon, run: () => navigate(item.page) })));

  return <div className={`app${collapsed ? ' app-narrow' : ''}`}>
    <a className="app-skip" href="#app-content">{ragText('Skip to content')}</a>
    <aside className={`app-side${menuOpen ? ' app-side-open' : ''}`} id="workspace-navigation">
      <div className="app-identity"><h1>{ragText(workspaceName)}</h1>
        <button type="button" className="app-icon-button app-collapse" aria-expanded={!collapsed} title={collapsed ? ragText('Expand navigation') : ragText('Collapse navigation')} aria-label={collapsed ? ragText('Expand navigation') : ragText('Collapse navigation')} onClick={() => setCollapsed(value => !value)}><Icon path="M4 5h16v14H4z M9 5v14"/></button>
      </div>
      <nav aria-label={ragText('Workspace navigation')}>
        {groups.map(group => <div className="app-nav-group" key={group.label}>
          <p>{ragText(group.label)}</p>
          {group.items.map(item => <a key={item.page} href={pathForPage(item.page)} title={collapsed ? ragText(item.label) : undefined} aria-label={ragText(item.label)} aria-current={page === item.page ? 'page' : undefined}
            onClick={event => {
              if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
              event.preventDefault(); setMenuOpen(false); navigate(item.page);
            }}><Icon path={item.icon}/><span>{ragText(item.label)}</span></a>)}
        </div>)}
      </nav>
    </aside>
    {menuOpen && <button type="button" className="app-backdrop" aria-label={ragText('Close menu')} onClick={() => setMenuOpen(false)}/>}
    <div className="app-body">
      <header className="app-top">
        <button type="button" className="app-icon-button app-menu" aria-label={menuOpen ? ragText('Close menu') : ragText('Menu')} aria-expanded={menuOpen} aria-controls="workspace-navigation" onClick={() => setMenuOpen(value => !value)}><Icon path="M4 7h16 M4 12h16 M4 17h16"/></button>
        <button type="button" className="app-search" aria-haspopup="dialog" onClick={() => setSearching(true)}><Icon path="M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0" size={16}/><span>{ragText('Go to a page or conversation')}</span><kbd>{mac ? '⌘ K' : 'Ctrl K'}</kbd></button>
        <LanguageMenu/>
        <details className="app-account" onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false; }}>
          <summary aria-label={ragText('Account menu')}><span aria-hidden="true">{name.slice(0, 1).toUpperCase()}</span></summary>
          <div tabIndex={-1}>
            <strong>{name}</strong><small>{profile.roles.join(', ') || ragText('No application roles')}</small>
            <label>{ragText('Appearance')}<select value={theme} onChange={event => { const next = event.target.value as Theme; setTheme(next); saveTheme(next); }}>
              <option value="system">{ragText('Match device')}</option><option value="light">{ragText('Light')}</option><option value="dark">{ragText('Dark')}</option></select></label>
            <button type="button" onClick={() => window.location.assign('/account')}>{ragText('Account')}</button>
            <button type="button" onClick={() => void keycloak.logout({ redirectUri: window.location.origin + '/' })}>{ragText('Sign out')}</button>
          </div>
        </details>
      </header>
      <ConnectionNotice onRecovered={onRecovered}/>
      <main id="app-content" tabIndex={-1} className="rag-shell rag-dashboard-shell rag-unified-shell">{children}</main>
    </div>
    {searching && <CommandMenu commands={[...pages, ...commands]} onClose={() => setSearching(false)}/>}
  </div>;
}
