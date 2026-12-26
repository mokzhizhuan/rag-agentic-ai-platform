export type RbacProfile = {mode: 'enforced' | 'shadow'; roles: string[]; permissions: string[]; live_enforcement: boolean};
export function parseRbac(value: unknown): RbacProfile {
  if (!value || typeof value !== 'object') throw new Error('Invalid permission profile.');
  const p = value as RbacProfile;
  if (!['enforced','shadow'].includes(p.mode) || p.live_enforcement !== (p.mode === 'enforced') || !Array.isArray(p.roles) || !Array.isArray(p.permissions) || !p.roles.every(v=>typeof v==='string') || !p.permissions.every(v=>typeof v==='string')) throw new Error('Invalid permission profile.');
  return p;
}
export function permits(profile: RbacProfile | undefined, ...caps: string[]) {
  return !profile || profile.mode === 'shadow' || caps.every(cap => profile.permissions.includes(cap));
}
const pages: Record<string,string[]> = {overview:[], models:[], chat:['chat'], documents:['knowledge.write'], create:['artifact.write'], workflows:['workflow'], retrieval:['engineering'], evaluation:['evaluation.read'], benchmarks:[], observability:['observability.read'], diagnostics:['diagnostics.read'], integration:['integration.read']};
export function permitsPage(profile: RbacProfile | undefined,page: string) {
  return Object.prototype.hasOwnProperty.call(pages,page) && permits(profile,...pages[page]);
}
