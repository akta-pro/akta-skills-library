#!/usr/bin/env python3
"""Regression checks for saved company-logo extraction (no network required)."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from normalize_logo import SOURCE, normalize_logo, safe_logo


COMPANY = '0000031'
URL = 'https://images.example.com/Logo%20Small.PNG?size=64&v=2'


def saved(response, status='ok'):
    return {'status': status, 'response': response}


class LogoTests(unittest.TestCase):
    def test_structured_json_and_exact_url(self):
        value = saved({'structuredContent': {'data': {'uuid': COMPANY, 'firmographic': {'logo_url': URL}}}})
        self.assertEqual(normalize_logo(COMPANY, value),
                         {'logo_url': URL, 'logo_source': SOURCE, 'logo_status': 'available', 'logo_detail': ''})

    def test_markdown_and_known_content_wrappers(self):
        markdown = f'# Example\nUUID: `{COMPANY}`\n## Firmographic\n- **Logo URL:** [Logo]({URL})\n## Customers\n- **Logo URL:** https://other.example.com/customer.png'
        response = {'content': [{'type': 'text', 'text': json.dumps({'result': markdown})}]}
        self.assertEqual(normalize_logo(COMPANY, saved(response))['logo_url'], URL)

    def test_underscore_markdown_and_angle_wrapper(self):
        result = normalize_logo(COMPANY, saved(f'## **Firmographic**\nlogo_url: <{URL}>'))
        self.assertEqual(result['logo_url'], URL)

    def test_related_company_logos_are_not_subject_logo(self):
        response = {'data': {'uuid': COMPANY, 'firmographic': {'name': 'Example'},
                             'customer_profile': {'firmographic': {'logo_url': URL}},
                             'investors': [{'firmographic': {'logo_url': URL}}]}}
        self.assertEqual(normalize_logo(COMPANY, saved(response))['logo_status'], 'missing')
        response = '## Customer profile\n### Firmographic\nLogo URL: https://customer.example.com/logo.png'
        # Related-company headings must never be accepted as the subject section.
        self.assertEqual(normalize_logo(COMPANY, saved(response))['logo_status'], 'missing')

    def test_missing_null_empty_and_partial(self):
        for value in (None, '', ' '):
            self.assertEqual(normalize_logo(COMPANY, saved({'firmographic': {'logo_url': value}}, 'partial'))['logo_status'], 'missing')
        self.assertEqual(normalize_logo(COMPANY, saved({'firmographic': {}}))['logo_url'], '')

    def test_unsafe_urls_are_invalid_without_throwing(self):
        for value in ('javascript:alert(1)', 'data:image/png;base64,aa', '//example.com/x',
                      'https://user:secret@example.com/x', 'https://example.com/a b',
                      'https://example.com/\nx', 'https://example.com:70000/x',
                      'https://example.com\\@evil.com/a', 17, ['url']):
            with self.subTest(value=value):
                self.assertEqual(safe_logo(value)[1], 'invalid')

    def test_identity_mismatch_in_json_and_markdown(self):
        for response in ({'data': {'uuid': '00000l1', 'firmographic': {'logo_url': URL}}},
                         'UUID: 00000l1\n## Firmographic\nLogo URL: '+URL):
            with self.assertRaisesRegex(ValueError, 'UUID'):
                normalize_logo(COMPANY, saved(response))

    def test_unavailable_response_preserves_actual_status(self):
        for status in ('restricted', 'error'):
            result = normalize_logo(COMPANY, {'status': status, 'detail': 'Actual source failure'})
            self.assertEqual(result['logo_status'], status)
            self.assertEqual(result['logo_detail'], 'Actual source failure')
            self.assertEqual(result['logo_source'], '')

    def test_malformed_success_envelopes_rejected(self):
        for value in ({}, {'status': 'ok'}, saved({'isError': True}), saved([])):
            with self.assertRaises(ValueError):
                normalize_logo(COMPANY, value)

    def test_conflicting_explicit_urls_are_not_guessed(self):
        response = {'structuredContent': {'firmographic': {'logo_url': URL}},
                    'content': [{'type': 'text', 'text': '## Firmographic\nLogo URL: https://other.example.com/logo.png'}]}
        self.assertEqual(normalize_logo(COMPANY, saved(response))['logo_status'], 'invalid')

    def test_cli_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)/'input.json'; output = Path(folder)/'logo.json'
            source.write_text(json.dumps(saved({'firmographic': {'logo_url': URL}})))
            result = subprocess.run([sys.executable, '-B', str(Path(__file__).with_name('normalize_logo.py')),
                                     '--company', COMPANY, '--input', str(source), '--output', str(output)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(output.read_text())['logo_url'], URL)


if __name__ == '__main__':
    unittest.main()
