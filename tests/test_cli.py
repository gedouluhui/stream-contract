import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def run(args,cwd):
    env=os.environ.copy();env['PYTHONPATH']=str(ROOT/'src')
    return subprocess.run([sys.executable,'-m','streamcontract',*args],cwd=cwd,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)


class CliTests(unittest.TestCase):
    def test_demo_has_reference_and_actual_broken_control(self):
        with tempfile.TemporaryDirectory() as d:
            r=run(['demo','--json','result.json'],d)
            self.assertEqual(r.returncode,0,r.stderr)
            result=json.loads(Path(d,'result.json').read_text(encoding='utf-8'))
            self.assertEqual(result['reference']['status'],'pass')
            self.assertEqual(result['broken_control']['status'],'fail')
            self.assertIsNotNone(result['broken_control']['first_failure'])
            self.assertIn('intentionally broken',result['note'])
            before=Path(d,'result.json').read_bytes()
            self.assertEqual(run(['demo','--json','result.json'],d).returncode,2)
            self.assertEqual(Path(d,'result.json').read_bytes(),before)
            self.assertEqual(run(['demo','--json','result.json','--force'],d).returncode,0)

    def test_summary_is_two_ascii_lines_and_keeps_the_verdict(self):
        with tempfile.TemporaryDirectory() as d:
            full = run(['demo'], d)
            short = run(['demo', '--summary'], d)
            self.assertEqual(short.returncode, full.returncode)
            self.assertEqual(short.stderr, '')
            lines = short.stdout.strip().splitlines()
            self.assertEqual(len(lines), 2, short.stdout)
            self.assertTrue(lines[0].startswith('reference: pass'))
            self.assertTrue(lines[1].startswith('broken:    fail'))
            # The card and any non-UTF-8 terminal must both survive this.
            short.stdout.encode('ascii')
            # The summary must not replace the report: --json still writes the full tree.
            both = run(['demo', '--summary', '--json', 'r.json'], d)
            self.assertEqual(both.returncode, 0)
            self.assertEqual(both.stdout.strip().splitlines()[0][:9], 'reference')
            written = json.loads(Path(d, 'r.json').read_text(encoding='utf-8'))
            self.assertEqual(written['reference']['status'], 'pass')

    def test_check_success_incomplete_and_invalid(self):
        complete=b'data: {"object":"chat.completion.chunk","choices":[{"index":0,"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'
        with tempfile.TemporaryDirectory() as d:
            for wire,want in [(complete,0),(complete.split(b'data: [DONE]')[0],1),(b'data: bad\n\n',1)]:
                Path(d,'input.sse').write_bytes(wire)
                r=run(['check','input.sse'],d)
                self.assertEqual(r.returncode,want,r.stderr)
                self.assertIn('status',json.loads(r.stdout))
            self.assertEqual(run(['check','absent.sse'],d).returncode,2)

    def test_check_cannot_replace_input_with_json(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d,'input.sse');p.write_bytes(b'data: x\n\n')
            r=run(['check','input.sse','--json','input.sse','--force'],d)
            self.assertEqual(r.returncode,2)
            self.assertEqual(p.read_bytes(),b'data: x\n\n')

    def test_closed_stdout_is_a_controlled_operational_error(self):
        script=(
            'import os,runpy,sys; '
            'os.close(sys.stdout.fileno()); '
            "sys.argv=['streamcontract','demo']; "
            "runpy.run_module('streamcontract',run_name='__main__')"
        )
        env=os.environ.copy();env['PYTHONPATH']=str(ROOT/'src')
        r=subprocess.run([sys.executable,'-c',script],cwd=ROOT,env=env,
                         capture_output=True,text=True,encoding='utf-8',
                         errors='replace',timeout=30)
        self.assertEqual(r.returncode,2,r.stderr)
        self.assertEqual(r.stdout,'')
        self.assertIn('streamcontract:',r.stderr)
        self.assertNotIn('Traceback',r.stderr)
        self.assertNotIn('Exception ignored',r.stderr)

if __name__=='__main__':
    unittest.main()
