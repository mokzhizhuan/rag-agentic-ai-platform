"""Verify committed release evidence; never create tags, push or upload backups."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

from common import ReleaseError, candidate_tree, git, outside_repository, require_source_audit, sha256
from backup import read_json, verify_payloads, VERIFY_SCHEMA
from regression import UNIT, DJANGO, FRONTEND, parse_test_summary


def expected_suites(phase13=False, phase15=False):
    counts = {'compose-config':False,'release-tooling':True,'django-check':False,
              'migration-check':False,'frontend-build':False}
    unit, django, frontend = UNIT, DJANGO, FRONTEND
    if phase13 or phase15:
        from suite_inventory import load
        plan = load(phase15=phase15)
        unit, django, frontend = plan['unit'], plan['django'], plan['frontend_groups']
        counts.update({'historical-fixture-fingerprint':False,'phase13-runtime-source':True,'dependency-check':False})
    counts.update({label:True for label in [*unit,*django]})
    for name,_,_ in frontend:
        counts.update({'compile-'+name:False,'marker-'+name:False,'frontend-'+name:True})
    return counts


def verify_regression(directory, tree, *, phase13=False, phase15=False, candidate=None):
    directory=outside_repository(directory)
    report=read_json(directory/'summary.json')
    if not isinstance(report,dict) or report.get('schema')!=('phase15-regression-v1' if phase15 else 'phase13-regression-v1' if phase13 else 'release-regression-v1') or report.get('status')!='pass':
        raise ReleaseError('Regression report is not a successful release report.')
    if report.get('candidate',{}).get('tree')!=tree:
        raise ReleaseError('Regression tested a different Git tree.')
    if (phase13 or phase15) and (candidate is None or report.get('candidate') != candidate):
        raise ReleaseError('Phase 13 regression must match the exact committed candidate.')
    required=expected_suites(phase13, phase15)
    rows=report.get('suites')
    if not isinstance(rows,list) or not all(isinstance(row,dict) for row in rows):
        raise ReleaseError('Regression suite evidence is invalid.')
    labels=[row.get('suite') for row in rows]
    if len(labels)!=len(required) or set(labels)!=set(required):
        raise ReleaseError('Required regression suite evidence is incomplete or duplicated.')
    total=0
    for row in rows:
        label=row['suite']; count=row.get('tests')
        if row.get('status')!='pass' or (required[label] and (type(count) is not int or count<=0)) or (not required[label] and count is not None):
            raise ReleaseError('Regression suite is not fully passing: '+label)
        name=label+'.log'
        path=directory/name
        if row.get('log')!=name or path.is_symlink() or not path.is_file() or sha256(path)!=row.get('sha256'):
            raise ReleaseError('Regression log missing or altered: '+label)
        if required[label]:
            kind='node' if label.startswith('frontend-') else 'python'
            if parse_test_summary(path.read_text(encoding='utf-8',errors='replace'),kind)!=count:
                raise ReleaseError('Regression log count differs from report: '+label)
        total+=count or 0
    if report.get('test_executions')!=total:
        raise ReleaseError('Regression total does not match suite counts.')
    return total


def verify_restore(directory, candidate):
    directory,manifest=verify_payloads(directory)
    report=read_json(directory/'restore-report.json')
    if manifest['source']!=candidate or not isinstance(report,dict) or report.get('schema')!=VERIFY_SCHEMA or report.get('status')!='pass':
        raise ReleaseError('Backup/restore evidence does not match the committed release.')
    if report.get('manifest_sha256')!=sha256(directory/'manifest.json') or report.get('source')!=candidate or report.get('isolated_container_removed') is not True:
        raise ReleaseError('Restore report does not match the backup manifest or cleanup was not confirmed.')
    for field in ('databases','media_reference_count','langflow_sqlite'):
        if field not in manifest or report.get(field)!=manifest[field]:
            raise ReleaseError('Restore report inventory differs from capture: '+field)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('regression_directory')
    parser.add_argument('backup_directory')
    parser.add_argument('--confirm-live-acceptance',required=True,action='store_true',
                        help='Operator confirms final browser/agent acceptance and service restart checks in release guide')
    parser.add_argument('--confirm-private-backup',required=True,action='store_true',
                        help='Operator confirms private protected backup and secondary copy integrity')
    args=parser.parse_args()
    try:
        candidate=candidate_tree(committed=True)
        if candidate['branch']!='phase11-agentic-ai' or git('rev-parse','--verify','refs/remotes/origin/phase11-agentic-ai')!=candidate['head']:
            raise ReleaseError('Expected committed phase11-agentic-ai synchronized with its local origin tracking ref; fetch/push first.')
        require_source_audit()
        total=verify_regression(args.regression_directory,candidate['tree'])
        verify_restore(args.backup_directory,candidate)
        print(json.dumps({'status':'pass','commit':candidate['head'],'tree':candidate['tree'],
                          'test_executions':total,'scope':'local development release; operator-attested browser checks; logical restore, not a full deployed restore'},indent=2))
        print('Release gate passed. Tag manually only after reviewing the documented limitations.')
        return 0
    except (ReleaseError,OSError,ValueError,KeyError,TypeError) as exc:
        print('RELEASE GATE NOT PASSED:',str(exc) if isinstance(exc,ReleaseError) else type(exc).__name__,file=sys.stderr)
        return 1


if __name__=='__main__':
    sys.exit(main())
