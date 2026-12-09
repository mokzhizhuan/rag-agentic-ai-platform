"""Explicit Phase 13 suite inventory; the Phase 11 plan remains unchanged."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRANCH = 'phase13-production-ai-engineering'
PRIVATE_MODULE = 'ai_frameworks.evaluation.import_evaluation_v2_test'
FIXTURE = '/tmp/phase10-9-7E-8I-integrated-bundle-v2.json'


def load(public=False):
    plan = json.loads((ROOT / 'scripts/phase13/regression-plan.json').read_text(encoding='utf-8'))
    if public:
        # Explicitly exclude only the privately held fixture module, never skip it silently.
        plan['django']['historical-evaluation'].remove(PRIVATE_MODULE)
    return plan
