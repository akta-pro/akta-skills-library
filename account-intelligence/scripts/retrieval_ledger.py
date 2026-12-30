#!/usr/bin/env python3
"""Check saved akta news pages and report the next unfinished retrieval work."""
import argparse
import datetime as dt
import json
from pathlib import Path


class EvidenceError(ValueError):
    pass


def integer(value, name, minimum=0):
    if type(value) is not int or value < minimum:
        raise EvidenceError(f'{name} must be an integer >= {minimum}')
    return value


def date(value):
    return dt.date.fromisoformat(str(value)[:10])


def periods(start, end):
    while start <= end:
        stop = min(end, start + dt.timedelta(days=29))
        yield start, stop
        start = stop + dt.timedelta(days=1)


def response_page(value):
    """Prefer structuredContent to the duplicate text transport; never guess empty."""
    totals = []

    def walk(obj, depth=0):
        if depth > 12:
            raise EvidenceError('response nesting is too deep')
        if isinstance(obj, str):
            try:
                obj = json.loads(obj)
            except json.JSONDecodeError:
                raise EvidenceError('response text is not complete JSON')
        if isinstance(obj, list):
            return obj, None
        if not isinstance(obj, dict):
            raise EvidenceError('unrecognized news response shape')
        if obj.get('truncated') is True or obj.get('is_truncated') is True:
            raise EvidenceError('response is marked truncated')
        error = obj.get('isError') is True or bool(obj.get('error'))
        code = obj.get('status_code', obj.get('http_status'))
        error = error or (type(code) is int and code >= 400)
        if error:
            message = json.dumps(obj, ensure_ascii=False).lower()
            restricted = code in (401, 403) or any(x in message for x in
                ('access denied', 'permission denied', 'forbidden', 'unauthorized'))
            return [], 'restricted' if restricted else 'unavailable'
        # A saved outcome wrapper cannot replace the actual returned evidence.
        if obj.get('status') in ('ok', 'partial', 'error', 'restricted') and 'response' in obj:
            return walk(obj['response'], depth + 1)
        for key in ('total', 'total_count', 'total_results'):
            if key in obj:
                totals.append(integer(obj[key], key))
        for key in ('pagination', 'meta'):
            if isinstance(obj.get(key), dict):
                for name in ('total', 'total_count', 'total_results'):
                    if name in obj[key]:
                        totals.append(integer(obj[key][name], name))
        if isinstance(obj.get('structuredContent'), (dict, list, str)):
            return walk(obj['structuredContent'], depth + 1)
        for key in ('articles', 'results', 'items', 'data', 'result'):
            if isinstance(obj.get(key), list):
                rows = obj[key]
                if 'count' in obj and integer(obj['count'], 'count') != len(rows):
                    raise EvidenceError('response count disagrees with saved records')
                return rows, None
        for key in ('data', 'result', 'response'):
            if isinstance(obj.get(key), (dict, str)):
                return walk(obj[key], depth + 1)
        blocks = obj.get('content')
        if isinstance(blocks, list):
            texts = [b['text'] for b in blocks if isinstance(b, dict)
                     and b.get('type') == 'text' and isinstance(b.get('text'), str)]
            if len(texts) == 1:
                return walk(texts[0], depth + 1)
        raise EvidenceError('no recognized records array in saved response')

    records, failure = walk(value)
    if len(set(totals)) > 1:
        raise EvidenceError('conflicting totals inside one saved response')
    if any(not isinstance(row, dict) or row.get('id') in (None, '') for row in records):
        raise EvidenceError('every saved news record must have a provider id')
    return records, totals[0] if totals else None, failure


def read_response(base, filename):
    if not isinstance(filename, str) or not filename:
        raise EvidenceError('response_file is missing')
    path = Path(filename)
    if path.is_absolute():
        raise EvidenceError('response_file must be relative to the input JSON folder')
    path = (base / path).resolve()
    if not path.is_relative_to(base):
        raise EvidenceError('response_file must stay inside the run folder')
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvidenceError(f'cannot read saved response: {exc}')


def check_request(page, company, start, end):
    offset = integer(page.get('offset'), 'offset')
    limit = integer(page.get('limit'), 'limit', 1)
    request = page.get('request')
    expected = {'primary_company': company, 'start_date': start.isoformat(),
                'end_date': end.isoformat(), 'offset': offset, 'limit': limit}
    if not isinstance(request, dict) or any(request.get(k) != v for k, v in expected.items()):
        raise EvidenceError('saved request does not match company, slice, offset and limit')
    allowed = set(expected) | {'full_enrichment', 'group_articles', 'sentiment', 'news_score'}
    if any(v not in (None, '', [], {}) for k, v in request.items() if k not in allowed):
        raise EvidenceError('news request includes an additional retrieval filter')
    if any(request.get(k) not in (None, 'all') for k in ('sentiment', 'news_score')):
        raise EvidenceError('news request restricts sentiment or score')
    if request.get('group_articles') not in (None, False):
        raise EvidenceError('save ungrouped news pages with group_articles=false')
    return offset, limit


def audit(raw, base_dir):
    """Return evidence-backed per-company states without changing saved files."""
    base = Path(base_dir).resolve()
    end = date(raw['as_of'])
    start = date(raw['start']) if raw.get('start') else end - dt.timedelta(days=raw.get('window_days', 30) - 1)
    if start > end:
        raise EvidenceError('start must not follow as_of')
    cap = raw.get('limits', {}).get('news_per_30_days')
    if cap is not None:
        integer(cap, 'news_per_30_days', 1)
    report = {'complete': True, 'companies': [], 'pending': [], 'issues': []}
    for company in raw.get('companies', []):
        cid = str(company.get('id', ''))
        item = {'id': cid, 'status': 'pending', 'news_retrieved': 0, 'record_ids': [],
                'slices_complete': 0, 'slices_total': 0, 'issues': [], 'pending': []}
        seen = set()
        failures = []
        capped = False

        def pending(a, b, offset, limit, reason):
            task = {'company': cid, 'start_date': a.isoformat(), 'end_date': b.isoformat(),
                    'offset': offset, 'limit': limit, 'reason': reason}
            item['pending'].append(task)

        slices = company.get('retrieval', {}).get('news_slices')
        if not isinstance(slices, list) or not slices:
            slices = []
            for a, b in periods(start, end):
                pending(a, b, 0, 25, 'Fetch the missing date slice')
            item['slices_total'] = len(item['pending'])
        valid = []
        for slice_ in slices:
            try:
                a, b = date(slice_['start']), date(slice_['end'])
                if not start <= a <= b <= end or (b-a).days >= 30:
                    raise EvidenceError('slice must be inside the requested window and at most 30 days')
                valid.append((a, b, slice_))
            except (KeyError, ValueError, TypeError) as exc:
                item['issues'].append(str(exc))
        cursor = start
        for a, b, slice_ in sorted(valid, key=lambda x: (x[0], x[1])):
            item['slices_total'] += 1
            if a < cursor:
                item['issues'].append(f'Overlapping date slice {a} to {b}')
            elif a > cursor:
                for x, y in periods(cursor, a-dt.timedelta(days=1)):
                    pending(x, y, 0, 25, 'Fetch the missing date slice')
                    item['slices_total'] += 1
            cursor = max(cursor, b+dt.timedelta(days=1))
            next_offset, page_size, known_total = 0, 25, None
            resume_offset = None
            exhausted, terminal_error, slice_bad = False, None, False
            pages = slice_.get('pages', [])
            if not isinstance(pages, list):
                pages = []
                item['issues'].append(f'{a} to {b}: pages must be an array')
            for page in sorted(pages, key=lambda p: p.get('offset', 0) if isinstance(p, dict)
                               and type(p.get('offset', 0)) is int else 0):
                try:
                    offset, page_size = check_request(page, cid, a, b)
                    if offset != next_offset:
                        slice_bad = True
                        resume_offset = next_offset if resume_offset is None else resume_offset
                        item['issues'].append(f'{a} to {b}: expected offset {next_offset}, found {offset}')
                    records, total, failure = response_page(read_response(base, page.get('response_file')))
                    if failure:
                        terminal_error = failure
                        continue  # A later successful retry at this offset supersedes it.
                    terminal_error = None
                    if total is not None:
                        if known_total is not None and total != known_total:
                            slice_bad = True
                            resume_offset = 0
                            item['issues'].append(f'{a} to {b}: provider total changed; refresh the slice')
                        known_total = total
                    if len(records) > page_size:
                        slice_bad = True
                        item['issues'].append(f'{a} to {b}: saved page exceeds the requested page size')
                    ids = [str(row['id']) for row in records]
                    item['news_retrieved'] += len(records)
                    if len(set(ids)) != len(ids) or seen.intersection(ids):
                        slice_bad = True
                        resume_offset = 0
                        item['issues'].append(f'{a} to {b}: repeated article IDs; reconcile the slice')
                    item['record_ids'].extend(x for x in dict.fromkeys(ids) if x not in seen)
                    seen.update(ids)
                    next_offset = max(next_offset, offset + len(records))
                    exhausted = False
                    for row in records:
                        mentions = row.get('company_mentions', [])
                        primary = {str(m['uuid']) for m in mentions if isinstance(m, dict)
                                   and m.get('is_primary') is True and m.get('uuid')} if isinstance(mentions, list) else set()
                        if primary and cid not in primary:
                            slice_bad = True
                            item['issues'].append(f'{a} to {b}: saved record names a different primary company')
                        stamp = next((row[k] for k in ('published_date', 'published_at', 'publish_date', 'date')
                                      if row.get(k)), None)
                        if stamp is not None and not a <= date(stamp) <= b:
                            slice_bad = True
                            item['issues'].append(f'{a} to {b}: saved record date falls outside its slice')
                    if known_total is not None and next_offset > known_total:
                        raise EvidenceError('retrieved records exceed the provider total')
                    if not records:
                        if known_total is not None and next_offset < known_total:
                            raise EvidenceError('empty page arrived before the provider total was reached')
                        exhausted = True
                    if known_total is not None and next_offset == known_total:
                        exhausted = True
                except (EvidenceError, KeyError, ValueError, TypeError) as exc:
                    slice_bad = True
                    item['issues'].append(f'{a} to {b}: {exc}')
                    retry_offset = page.get('offset', next_offset) if isinstance(page, dict) else next_offset
                    resume_offset = retry_offset if resume_offset is None else resume_offset
            if exhausted and not slice_bad:
                item['slices_complete'] += 1
            elif terminal_error and not slice_bad:
                failures.append(terminal_error)
            elif cap is not None and next_offset >= cap and not slice_bad:
                capped = True
            else:
                pending(a, b, resume_offset if resume_offset is not None else next_offset, page_size, 'Repair saved evidence and resume' if slice_bad
                        else 'Fetch the next page; a short page alone is not proof of exhaustion')
        if valid and cursor <= end:
            for a, b in periods(cursor, end):
                pending(a, b, 0, 25, 'Fetch the missing date slice')
                item['slices_total'] += 1
        if not valid and slices:
            for a, b in periods(start, end):
                pending(a, b, 0, 25, 'Replace the invalid date-slice manifest')
            item['slices_total'] = len(item['pending'])
        if cap is not None and item['news_retrieved'] > ((end-start).days//30 + 1) * cap:
            item['issues'].append('retrieval exceeds the explicitly requested news budget')
        if item['issues'] or item['pending']:
            item['status'] = 'pending'
        elif failures:
            item['status'] = 'partial' if item['news_retrieved'] else (
                'restricted' if all(x == 'restricted' for x in failures) else 'unavailable')
        elif capped:
            item['status'] = 'capped'
        else:
            item['status'] = 'complete'
        report['complete'] = report['complete'] and item['status'] == 'complete'
        report['companies'].append(item)
        report['pending'].extend(item['pending'])
        report['issues'].extend({'company': cid, 'detail': x} for x in item['issues'])
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['next', 'check'])
    p.add_argument('--input', required=True, type=Path)
    p.add_argument('--report', '--output', dest='report', type=Path,
                   help='Optional compact report; saved raw pages stay unchanged')
    args = p.parse_args()
    try:
        report = audit(json.loads(args.input.read_text(encoding='utf-8')), args.input.parent)
    except (OSError, ValueError, TypeError) as exc:
        p.error(str(exc))
    compact = {**report, 'companies': [{k: v for k, v in c.items() if k != 'record_ids'}
                                       for c in report['companies']]}
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(compact, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'companies': len(report['companies']), 'complete': report['complete'],
                      'pending_pages_or_slices': len(report['pending']), 'issues': len(report['issues'])}))
    for task in report['pending'][:20]:
        print(json.dumps(task))
    for issue in report['issues'][:20]:
        print(json.dumps(issue))
    if len(report['pending']) > 20:
        print(f"{len(report['pending'])-20} more tasks; use --report to see the full queue. This is a display limit only.")
    if args.command == 'check' and (report['pending'] or report['issues']):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
