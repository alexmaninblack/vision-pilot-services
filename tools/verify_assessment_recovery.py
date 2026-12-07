# SPDX-FileCopyrightText: 2026 maninblack
# SPDX-License-Identifier: Apache-2.0
"""Verify VP-TC-07 from a clean Git checkout and write a run receipt."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import platform
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPECIFICATION = ROOT / 'specification/assessment-recovery.json'


def git(*arguments):
    return subprocess.check_output(['git', *arguments], cwd=ROOT, text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', required=True, type=Path)
    args = parser.parse_args()
    if args.receipt.resolve().is_relative_to(ROOT):
        parser.error('Write the receipt outside the checkout.')
    if git('status', '--porcelain', '--untracked-files=all'):
        parser.error('The verification checkout must be clean.')

    source = SPECIFICATION.read_bytes()
    spec = json.loads(source)
    verification = spec['verification']
    implementation = [ref['path'] for ref in spec['design']['source']]
    if git('diff', '--name-only', spec['design']['sourceRevision'], 'HEAD', '--', *implementation):
        parser.error('The implementation differs from the specification source links.')

    for path in ('common', 'apps/assessment', 'tests'):
        sys.path.insert(0, str(ROOT / path))
    suite = unittest.defaultTestLoader.loadTestsFromName(verification['testClass'])
    names = {test.id().rsplit('.', 1)[-1] for test in suite}
    if names != {check['test'] for check in verification['checks']}:
        parser.error('The specification and executable check list differ.')

    log = StringIO()
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    passed = result.wasSuccessful() and not result.skipped
    print(log.getvalue(), end='')
    receipt = {
        'verificationId': verification['id'],
        'revision': git('rev-parse', 'HEAD'),
        'specificationSha256': sha256(source).hexdigest(),
        'testsSha256': sha256((ROOT / verification['testSource']).read_bytes()).hexdigest(),
        'startedFromCleanCheckout': True,
        'completedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'python': platform.python_version(),
        'environment': f'{platform.system()} {platform.machine()}',
        'passed': passed,
        'testsRun': result.testsRun,
        'log': log.getvalue(),
    }
    with args.receipt.open('x', encoding='utf-8') as output:
        json.dump(receipt, output, indent=2)
        output.write('\n')
    return 0 if passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
