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

/** Why a source of a saved answer is no longer shown as it was. */
export const sourceNote = (availability: 'removed' | 'changed') => ragText(availability === 'removed'
  ? 'This document is no longer available to you' : 'This document changed after the answer was written');
