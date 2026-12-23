import type { Page } from '../../services/routes';

export const navigation: { label: string; items: { page: Page; label: string; icon: string }[] }[] = [
  { label: 'Workspace', items: [
    { page: 'overview', label: 'Dashboard', icon: 'M4 4h7v9H4z M13 4h7v5h-7z M13 11h7v9h-7z M4 15h7v5H4z' },
    { page: 'chat', label: 'AI Assistant', icon: 'M4 5h16v11H9l-5 4z' },
    { page: 'documents', label: 'Knowledge Library', icon: 'M5 4h4v16H5z M9 4h4v16H9z M14 5l4-1 3 15-4 1z' },
    { page: 'create', label: 'Create Studio', icon: 'M4 20l1-5L16 4l4 4L9 19z M13 7l4 4' },
    { page: 'workflows', label: 'Automation', icon: 'M4 4h7v5H4z M13 15h7v5h-7z M7.5 9v8.5H13 M16.5 15V6.500H11' },
  ] },
  { label: 'Quality', items: [
    { page: 'retrieval', label: 'Retrieval Lab', icon: 'M16 16l5 5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0' },
    { page: 'evaluation', label: 'Evaluation', icon: 'M4 4h16v16H4z M8 12l3 3 5-6' },
    { page: 'benchmarks', label: 'Benchmarks', icon: 'M4 4v16h16 M8.500 16v-5 M13 16V7 M17.500 16v-3' },
  ] },
  { label: 'Operations', items: [
    { page: 'models', label: 'Models', icon: 'M7 7h10v10H7z M10 3v4 M14 3v4 M10 17v4 M14 17v4 M3 10h4 M3 14h4 M17 10h4 M17 14h4' },
    { page: 'observability', label: 'Observability', icon: 'M2 12h5l3-8 4 16 3-8h5' },
    { page: 'diagnostics', label: 'Diagnostics', icon: 'M3 4h18v6H3z M3 14h18v6H3z M6.500 7h1 M6.500 17h1' },
    { page: 'integration', label: 'Integrations', icon: 'M9 15l6-6 M11 6l2-2a4 4 0 0 1 6 6l-2 2 M13 18l-2 2a4 4 0 0 1-6-6l2-2' },
  ] },
];
