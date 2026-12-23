# Frontend

React 19 and TypeScript, served by Vite. All data comes from the Django REST API.

- **Shell:** `src/features/shell` holds the sidebar (dark in both themes), top bar, search menu (Ctrl K) and connection notice. Each page has its own address, so refresh, bookmarks and the back button work.
- **Dashboard:** `src/features/overview` shows headline figures, questions per day, items that need attention, recent conversations and the library. It uses existing APIs only; activity covers the latest 100 questions the observability API returns. A failed source shows as unavailable without hiding the rest. "Ask your library" switches the assistant to document mode (Standard RAG) when the library has documents.
- **Colours:** `src/tokens.css` defines light and dark themes. Use its variables; do not add fixed colours. Yellow marks only cited evidence and the current page.
- **Connection:** `src/services/connection.ts` sends every API request. Reads time out after 60 seconds and are tried up to three times. Changes are sent once, because a lost reply does not mean the change failed. While the backend is unreachable the app says so, keeps your work, checks again automatically and reloads data when it returns.
- **Text:** wrap interface text in `ragText()` and add it to all four files in `src/i18n/locales`. Check with `npm run i18n:check`.
- **Permissions:** pages the account may not use are hidden and not requested. The server still enforces access.

## History

### Phase 16.9 preview candidate

One integration navigation item in existing dark shell. Six panels expose the fourteen existing authenticated GET routes, manual refresh only, with request cleanup on view changes. No new backend routes, dependencies or migration. Static compatibility does not prove health; historical and quality metrics are separate, unavailable values are not zero, verification depends on server. Workflow provenance and exports limited to latest 50 in default 30-day window. Artifact view is metadata-only. Existing workflow studio handles downloads. A shared scoped workspace-theme.css and targeted React inline color corrections harmonize all ten workspace pages. Operator approved visual balance and text visibility on 2026-12-10. Production build and 12 contract tests passed after the correction. Authenticated overview and quality data rendered in the browser; visible legacy jobs/artifacts requests returned 200. Full endpoint-specific browser verification, four historical DevTools errors, polling optimization and formal accessibility audit remain open for Phase 16.10. The workspace contract test group is registered in local Phase 16 regression and hosted CI. No claim of full browser endpoint acceptance or hosted CI success is made.
