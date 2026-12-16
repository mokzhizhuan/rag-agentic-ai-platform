# Phase 16.10 consolidated candidate

Baseline: 0e392d8f4a9b507871ab87ed7beb61af5c93b269. Phase 16.9 local regression and remote synchronization required before install.

## Changes
- Global artifact poll replaced by serialized, revision-guarded reads. Visible active: 3s; relevant idle: 30s; other visible idle: 60s (discover work from another browser); hidden: paused. Focus/visibility and mutations refresh. Completed IDs and active-to-idle transition trigger artifact refresh; local elapsed timer is confined to GenerationJobs.
- Durable agent, quality and workflow panels use visibility-aware serialized scheduled polling; their existing mutation/revision protections remain. Manual mutations can still overlap an already-started read in these panels; stale results are rejected.
- Owner-scoped `has_active_jobs` is additive to bounded legacy job list; workflow-export jobs excluded as before. Existing cancellation and quotas retained.
- JWT header size limit and control-character identity rejection. API error responses use safe status text; agent allowlist and Retry-After preserved. Generic validation errors intentionally replace arbitrary server details.
- New frontend contracts registered in local regression and hosted CI. Existing JWT suite extended. Expected delta +21 executions (17 frontend, 2 JWT, 2 quota/owner activity), subject to actual runner results.

## Acceptance still required
Browser: verify all six integration tabs, selected details and expected unavailable legacy exports; idle 2-minute request count; active job and cancellation, focus/hidden, no duplicate polling, safe errors, keyboard navigation. Do not submit paid inference. Existing full security and framework suites must pass; no claim of a complete penetration test, accessibility certification, or reduced host RAM. Record idle Docker/Windows snapshot before and after under comparable workload. No theme, Docker settings, model/provider, database schema or stored data changes. Historical backup cleanup, full production hardening and unverified console errors remain follow-up work, not silently accepted.
