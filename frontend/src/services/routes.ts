/** One address per page, so refresh, bookmarks and the back button work. */
export const pages = ['overview', 'chat', 'documents', 'create', 'workflows', 'retrieval', 'evaluation', 'benchmarks', 'models', 'observability', 'diagnostics', 'integration'] as const;
export type Page = typeof pages[number];

export function pathForPage(page: Page): string {
    return page === 'overview' ? '/' : `/${page}`;
}
export function pageFromPath(path: string): Page {
    const name = path.replace(/^\/|\/$/g, '');
    return pages.find(page => page === name) ?? 'overview';
}
