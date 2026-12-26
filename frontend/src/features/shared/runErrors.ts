import { ragText } from '../../ragLanguage';

// Why background work stopped, in plain words. Codes without an entry are shown as they are.
const words: Record<string, string> = {
  access_revoked: 'Stopped because your access or role changed. Sign in again, or ask an administrator.',
  uncertain_execution: 'Stopped after an interruption. The last step may already have run, so it was not repeated.',
  time_limit: 'Stopped at the time limit.',
  deadline_expired: 'The time to finish or approve this ran out.',
  retrieval_evidence_changed: 'A source changed or is no longer available, so the result was not kept.',
};
export const runError = (code: string) => words[code] ? ragText(words[code]) : code;
