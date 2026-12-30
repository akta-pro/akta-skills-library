#!/usr/bin/env python3
"""Regression checks for saved-page completion and truthful partial runs."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from retrieval_ledger import audit, response_page, EvidenceError


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.raw = {'start': '2026-11-01', 'as_of': '2026-11-30', 'limits': {},
                    'companies': [{'id': 'test001', 'retrieval': {'news_slices': [
                        {'start': '2026-11-01', 'end': '2026-11-30', 'pages': []}]}}]}
        self.pages = self.raw['companies'][0]['retrieval']['news_slices'][0]['pages']

    def tearDown(self):
        self.tmp.cleanup()

    def page(self, offset, ids, total=None, limit=2, body=None):
        data = {'data': [{'id': i, 'published_date': '2026-11-15'} for i in ids], 'count': len(ids)}
        if total is not None:
            data['total'] = total
        result = body if body is not None else {'structuredContent': data,
            'content': [{'type': 'text', 'text': json.dumps(data)}], 'isError': False}
        filename = f'page_{len(self.pages)}.json'
        (self.base / filename).write_text(json.dumps(result))
        p = {'offset': offset, 'limit': limit, 'response_file': filename,
             'request': {'primary_company': 'test001', 'start_date': '2026-11-01',
                         'end_date': '2026-11-30', 'offset': offset, 'limit': limit,
                         'full_enrichment': True, 'group_articles': False}}
        self.pages.append(p)
        return p

    def result(self):
        return audit(self.raw, self.base)['companies'][0]

    def test_total_reconciles_and_transport_is_not_duplicated(self):
        self.page(0, [1, 2], 3)
        self.page(2, [3], 3)
        r = self.result()
        self.assertEqual((r['status'], r['news_retrieved'], r['record_ids']),
                         ('complete', 3, ['1', '2', '3']))

    def test_short_page_without_total_needs_empty_terminal_page(self):
        self.page(0, [1])
        self.assertEqual(self.result()['status'], 'pending')
        self.page(1, [])
        self.assertEqual(self.result()['status'], 'complete')

    def test_short_page_with_total_still_needs_remaining_records(self):
        self.page(0, [1], 3)
        r = self.result()
        self.assertEqual(r['pending'][0]['offset'], 1)
        self.assertEqual(r['news_retrieved'], 1)

    def test_empty_before_total_is_not_complete(self):
        self.page(0, [1, 2], 3)
        self.page(2, [], 3)
        self.assertEqual(self.result()['status'], 'pending')

    def test_missing_middle_page_preserves_saved_progress(self):
        self.page(0, [1, 2], 6)
        self.page(4, [5, 6], 6)
        r = self.result()
        self.assertEqual((r['status'], r['news_retrieved'], r['pending'][0]['offset']),
                         ('pending', 4, 2))
        self.page(2, [3, 4], 6)
        self.assertEqual(self.result()['status'], 'complete')

    def test_duplicate_ids_and_total_drift_do_not_pass(self):
        self.page(0, [1, 2], 4)
        self.page(2, [2, 3], 5)
        r = self.result()
        self.assertEqual(r['status'], 'pending')
        self.assertEqual(r['news_retrieved'], 4)
        self.assertEqual(set(r['record_ids']), {'1', '2', '3'})
        self.assertGreaterEqual(len(r['issues']), 2)

    def test_actual_error_is_truthfully_unavailable_and_retry_can_complete(self):
        self.page(0, [], body={'isError': True, 'content': [{'type': 'text', 'text': 'timeout'}]})
        self.assertEqual(self.result()['status'], 'unavailable')
        self.page(0, [1], 1)
        self.assertEqual(self.result()['status'], 'complete')

    def test_actual_access_denial_is_restricted(self):
        self.page(0, [], body={'status_code': 403, 'error': 'Forbidden'})
        r = self.result()
        self.assertEqual((r['status'], r['news_retrieved'], r['pending']), ('restricted', 0, []))

    def test_failure_after_some_data_is_partial(self):
        self.page(0, [1, 2], 5)
        self.page(2, [], body={'isError': True, 'error': 'Temporary service failure'})
        self.assertEqual((self.result()['status'], self.result()['news_retrieved']), ('partial', 2))

    def test_claimed_failure_cannot_replace_response_evidence(self):
        self.page(0, [], body={'status': 'error', 'detail': 'Not an actual tool return'})
        self.assertEqual(self.result()['status'], 'pending')

    def test_request_company_and_filters_are_enforced(self):
        p = self.page(0, [1], 1)
        p['request']['primary_company'] = 'wrongid'
        self.assertEqual(self.result()['status'], 'pending')
        p['request']['primary_company'] = 'test001'
        p['request']['sentiment'] = 'positive'
        self.assertEqual(self.result()['status'], 'pending')
        p['request']['sentiment'] = 'all'
        self.assertEqual(self.result()['status'], 'complete')

    def test_missing_slices_and_window_gaps_are_queued(self):
        self.raw['start'] = '2026-10-01'
        self.page(0, [], 0)
        r = self.result()
        self.assertEqual(r['status'], 'pending')
        self.assertEqual(r['pending'][0]['start_date'], '2026-10-01')
        self.assertEqual(r['pending'][0]['end_date'], '2026-10-30')

    def test_unknown_shape_and_truncation_are_not_empty_results(self):
        for value in ({'message': 'no data'}, {'truncated': True, 'data': []}):
            with self.assertRaises(EvidenceError):
                response_page(value)

    def test_nested_text_json_is_supported(self):
        rows, total, failure = response_page({'content': [{'type': 'text', 'text':
            json.dumps({'result': {'items': [{'id': 'a'}], 'pagination': {'total_count': 1}}})}]})
        self.assertEqual((rows, total, failure), ([{'id': 'a'}], 1, None))

    def test_explicit_cap_is_capped_not_complete(self):
        self.raw['limits']['news_per_30_days'] = 2
        self.page(0, [1, 2], 100)
        self.assertEqual(self.result()['status'], 'capped')
        self.raw['limits']['news_per_30_days'] = None
        self.assertEqual(self.result()['status'], 'pending')

    def test_empty_success_is_valid(self):
        self.page(0, [], 0)
        self.assertEqual(self.result()['status'], 'complete')

    def test_record_date_must_match_saved_slice(self):
        self.page(0, [], body={'data': [{'id': 1, 'published_date': '2025-01-01'}], 'total': 1})
        self.assertEqual(self.result()['status'], 'pending')

    def test_provider_primary_company_cannot_contradict_manifest(self):
        self.page(0, [], body={'data': [{'id': 1, 'company_mentions': [
            {'uuid': 'another', 'is_primary': True}]}], 'total': 1})
        self.assertEqual(self.result()['status'], 'pending')


if __name__ == '__main__':
    unittest.main()
