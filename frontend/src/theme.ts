export type Theme = 'system' | 'light' | 'dark';
const key = 'rag.ui.theme';
const dark = () => window.matchMedia('(prefers-color-scheme: dark)');

export function readTheme(): Theme {
  try { const value = localStorage.getItem(key); if (value === 'light' || value === 'dark') return value; } catch { /* optional preference */ }
  return 'system';
}
function paint(theme: Theme) {
  document.documentElement.dataset.theme = theme === 'system' ? (dark().matches ? 'dark' : 'light') : theme;
}
export function saveTheme(theme: Theme) {
  try { localStorage.setItem(key, theme); } catch { /* optional preference */ }
  paint(theme);
}
export function startTheme() {
  paint(readTheme());
  dark().addEventListener('change', () => paint(readTheme()));
}
