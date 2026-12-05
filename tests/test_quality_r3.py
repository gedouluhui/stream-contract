"""Review regressions: complete must mean supported terminal semantics."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import tomllib
except ImportError:
    import tomli as tomllib

import streamcontract
from streamcontract import audit, collect_chat

ROOT = Path(__file__).resolve().parents[1]


class ReleaseMetadataTests(unittest.TestCase):
    def test_release_metadata_runtime_and_install_docs_match_current_version(self):
        project = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))['project']
        version = project['version']
        self.assertEqual(streamcontract.__version__, version)
        self.assertEqual(project['dependencies'], [])
        self.assertEqual(project['urls']['Homepage'],
                         f'https://github.com/gedouluhui/stream-contract/releases/tag/v{version}')
        command = ('python -m pip install "https://github.com/gedouluhui/stream-contract/'
                   f'releases/download/v{version}/streamcontract-{version}-py3-none-any.whl"')
        for name in ('README.md', 'README.zh-CN.md'):
            with self.subTest(name=name):
                text = (ROOT / name).read_text(encoding='utf-8')
                self.assertIn(command, text)
                self.assertIn('python -m pip install .', text)
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertIn(f'python scripts/check_sdist.py dist/streamcontract-{version}.tar.gz', readme)
        changelog = (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        self.assertIn('## Unreleased', changelog)
        self.assertIn(f'## {version} — 2026-11-30', changelog)


def wire(reason='stop', usage=None):
    obj = {'object': 'chat.completion.chunk',
           'choices': [{'index': 0, 'delta': {'content': 'x'}, 'finish_reason': reason}]}
    text = json.dumps(obj)
    if usage is not None:
        text = text[:-1] + ',"usage":' + usage + '}'
    return ('data: ' + text + '\n\ndata: [DONE]\n\n').encode()


class QualityR3(unittest.TestCase):
    def test_exponent_overflow_cannot_complete(self):
        for number in ('1e309', '-1e309', '1e99999'):
            r = collect_chat([wire(usage='{"total_tokens":'+number+'}')])
            self.assertEqual(r['status'], 'profile_error')
            self.assertIsNone(r['usage'])
            json.dumps(r, allow_nan=False)

    def test_terminal_reason_is_not_arbitrary_string(self):
        for reason, status in [('', 'profile_error'), ('bogus', 'unsupported'),
                               ('tool_calls', 'unsupported'), ('function_call', 'unsupported')]:
            self.assertEqual(collect_chat([wire(reason)])['status'], status)

    def test_supported_terminal_and_finite_numbers_still_complete(self):
        for reason in ('stop', 'length', 'content_filter'):
            r = collect_chat([wire(reason, '{"total_tokens":5,"ratio":1e-300}')])
            self.assertEqual(r['status'], 'complete')
            self.assertEqual(r['usage']['total_tokens'], 5)

    def test_large_oracle_integer_rejected_before_encoder(self):
        # Wrong fix to expose: check size only after JSONEncoder serialized the int.
        with patch.object(json.JSONEncoder, 'iterencode', side_effect=AssertionError('encoder reached')):
            with self.assertRaisesRegex(ValueError, 'integer'):
                audit(b'x', lambda _: 0, 1 << 5000)

    def test_large_client_integer_fails_with_value_error(self):
        r = audit(b'x', lambda _: 1 << 5000, None)
        self.assertEqual(r['status'], 'fail')
        self.assertEqual(r['first_failure'].get('exception'), 'ValueError')
        self.assertNotIn('actual', r['first_failure'])

    def test_normal_and_negative_integers_preserved(self):
        for n in [0, -1, 2**63, -(2**63), 1 << 4095]:
            self.assertEqual(audit(b'x', lambda _, n=n: n, n)['status'], 'pass')

    def test_huge_incoming_integer_is_profile_error(self):
        r = collect_chat([wire(usage='{"total_tokens":' + str(1 << 5000) + '}')])
        self.assertEqual(r['status'], 'profile_error')
        self.assertIsNone(r['usage'])


if __name__ == '__main__':
    unittest.main()
