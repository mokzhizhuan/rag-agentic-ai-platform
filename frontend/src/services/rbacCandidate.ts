export type RbacProfile = {mode: 'shadow' | 'isolated-test'; roles: string[]; permissions: string[]; live_enforcement: false};
export function parseRbac(value: unknown): RbacProfile {
  if (!value || typeof value !== 'object') throw new Error('Invalid permission profile.');
  const p = value as RbacProfile;
  if (!['shadow','isolated-test'].includes(p.mode) || p.live_enforcement !== false || !Array.isArray(p.roles) || !Array.isArray(p.permissions) || !p.roles.every(v=>typeof v==='string') || !p.permissions.every(v=>typeof v==='string')) throw new Error('Invalid permission profile.');
  return p;
}
export function permits(profile: RbacProfile | undefined, ...caps: string[]) {
  return !profile || profile.mode === 'shadow' || caps.every(cap => profile.permissions.includes(cap));
}
const pages: Record<string,string[]> = {overview:[], models:[], chat:['chat'], documents:['knowledge.write'], create:['artifact.write'], workflows:['workflow'], retrieval:['engineering'], evaluation:['evaluation.read'], benchmarks:['engineering'], observability:['observability.read'], diagnostics:['diagnostics.read'], integration:['integration.read']};
export function permitsPage(profile: RbacProfile | undefined,page: string) {
  return Object.prototype.hasOwnProperty.call(pages,page) && permits(profile,...pages[page]);
}
