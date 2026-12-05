"""Exercise the public async example as an installed-checkout user would."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AsyncExampleTests(unittest.TestCase):
    def test_example_proves_parity_broken_control_and_cleanup(self):
        env = os.environ.copy()
        env['PYTHONPATH'] = str(ROOT / 'src')
        result = subprocess.run([sys.executable, 'scripts/example_async.py'], cwd=ROOT,
                                env=env, capture_output=True, text=True, encoding='utf-8',
                                errors='replace', timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, '')
        self.assertNotIn('Traceback', result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report['schema'], 'streamcontract.async-example.v1')
        self.assertEqual(report['reference']['status'], 'pass')
        self.assertEqual(report['broken_control']['status'], 'fail')
        self.assertIsNotNone(report['broken_control']['first_failure'])
        self.assertTrue(report['sync_async_parity'])
        self.assertEqual(report['adapter_close_calls'], report['reference']['checked'])


if __name__ == '__main__':
    unittest.main()
