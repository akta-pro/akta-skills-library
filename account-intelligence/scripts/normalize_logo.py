#!/usr/bin/env python3
"""Extract the company's explicit logo from a saved akta company_data response."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit


SOURCE = 'company_data.firmographic.logo_url'
STATES = {'ok', 'partial', 'restricted', 'error'}


def check_uuid(value, company):
    # akta identifiers are opaque strings, not RFC UUIDs.
    if not isinstance(value, str) or not value.strip() or value != company:
        raise ValueError('Response company UUID does not match the requested company')


def documents(value, company, depth=0):
    """Unwrap only provider/MCP response containers, never related-company data."""
    if depth > 12:
        raise ValueError('Response contains too many nested envelopes')
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            pattern = r'(?im)^\s*(?:[-*+]\s+)?[*_]{0,2}(?:akta\s+)?UUID\s*:[*_]{0,2}\s*`?([^`\s*]+)'
            for identity in re.findall(pattern, value):
                check_uuid(identity, company)
            return [value]
        return documents(decoded, company, depth + 1)
    if not isinstance(value, dict):
        raise ValueError('A successful response must contain a provider object or Markdown')
    if value.get('isError') is True:
        raise ValueError('MCP isError:true contradicts the saved successful status')
    for key in ('uuid', 'company_uuid'):
        if key in value:
            check_uuid(value[key], company)
    result, wrapped = [], False
    for key in ('structuredContent', 'data', 'result'):
        if isinstance(value.get(key), (dict, str)):
            wrapped = True
            result.extend(documents(value[key], company, depth + 1))
    if isinstance(value.get('content'), list):
        blocks = [b['text'] for b in value['content']
                  if isinstance(b, dict) and b.get('type') == 'text' and isinstance(b.get('text'), str)]
        if blocks:
            wrapped = True
            for block in blocks:
                result.extend(documents(block, company, depth + 1))
    return result if wrapped else [value]


def logo_values(docs):
    """Read logo_url only from the subject company's Firmographic section."""
    for doc in docs:
        if isinstance(doc, dict):
            firmographic = doc.get('firmographic')
            if isinstance(firmographic, dict) and 'logo_url' in firmographic:
                yield firmographic['logo_url']
            continue
        section = None
        parents = []
        for line in doc.splitlines():
            heading = re.match(r'^\s*(#{1,6})\s+(.+?)\s*#*\s*$', line)
            if heading:
                level = len(heading[1])
                name = heading[2].strip().strip('*').strip().casefold()
                while parents and parents[-1][0] >= level:
                    parents.pop()
                # company_data uses a top-level company title and level-two
                # data sections. Do not descend into related-company profiles.
                related = any(re.search(r'customer|investor|subsidiar|parent compan|competitor', n)
                              for _, n in parents)
                if name == 'firmographic' and level <= 2 and not related:
                    section = level
                else:
                    section = None
                parents.append((level, name))
            if section is not None:
                match = re.match(r'^\s*(?:[-*+]\s+)?(?:\*\*)?(?:Logo URL|logo_url)(?:\*\*)?\s*:\s*(?:\*\*)?\s*(.*?)\s*$', line, re.I)
                if match:
                    yield match[1]


def safe_logo(value):
    """Return an HTTP(S) URL unchanged, or an explicit missing/invalid outcome."""
    if value is None or value == '':
        return '', 'missing', 'No firmographic.logo_url was supplied'
    if not isinstance(value, str):
        return '', 'invalid', 'firmographic.logo_url must be a string'
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return '', 'invalid', 'Invalid firmographic.logo_url: control characters'
    value = value.strip()
    wrapper = re.fullmatch(r'\[[^\]\r\n]*\]\((.*)\)', value)
    if wrapper:
        value = wrapper[1].strip()
    if value.startswith('<') and value.endswith('>'):
        value = value[1:-1].strip()
    if not value:
        return '', 'missing', 'No firmographic.logo_url was supplied'
    try:
        if any(c.isspace() for c in value) or '\\' in value:
            raise ValueError('whitespace or backslashes')
        parsed = urlsplit(value)
        if parsed.scheme not in {'http', 'https'} or not parsed.hostname:
            raise ValueError('expected HTTP(S) URL with hostname')
        if parsed.username is not None or parsed.password is not None:
            raise ValueError('credentials are not permitted')
        parsed.port
    except ValueError as exc:
        return '', 'invalid', f'Invalid firmographic.logo_url: {exc}'
    return value, 'available', ''


def normalize_logo(company, envelope):
    """Normalize a saved {status, response, detail?} company_data envelope."""
    check_uuid(company, company)
    if not isinstance(envelope, dict) or envelope.get('status') not in STATES:
        raise ValueError('Saved response needs status ok, partial, restricted, or error')
    status = envelope['status']
    if status in {'restricted', 'error'}:
        return {'logo_url': '', 'logo_source': '', 'logo_status': status,
                'logo_detail': str(envelope.get('detail') or f'company_data reported {status}')}
    if 'response' not in envelope:
        raise ValueError('Save the unaltered company_data response under response')
    docs = documents(envelope['response'], company)
    outcomes = [safe_logo(value) for value in logo_values(docs)]
    available = {url for url, outcome, _ in outcomes if outcome == 'available'}
    if len(available) > 1:
        url, outcome, detail = '', 'invalid', 'Conflicting firmographic.logo_url values in the saved response'
    elif available:
        url, outcome, detail = next(iter(available)), 'available', ''
    else:
        url, outcome, detail = next((x for x in outcomes if x[1] == 'invalid'), safe_logo(None))
    return {'logo_url': url, 'logo_source': SOURCE if url else '',
            'logo_status': outcome, 'logo_detail': detail}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--company', required=True, help='Resolved akta company UUID')
    parser.add_argument('--input', required=True, type=Path, help='Saved company_data response envelope')
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    try:
        result = normalize_logo(args.company, json.loads(args.input.read_text(encoding='utf-8')))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    except (OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
