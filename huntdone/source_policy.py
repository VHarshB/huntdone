"""Conservative normalization of approved public employer boards.

A board snapshot is evidence of listing, not independent application-form
verification. Never infer a job's location from its employer's home country.
"""
import math
import re
from urllib.parse import urlsplit, urlunsplit
import httpx

HOSTS = {'greenhouse': {'boards.greenhouse.io', 'job-boards.greenhouse.io'},
         'lever': {'jobs.lever.co'}, 'ashby': {'jobs.ashbyhq.com'}}
US_STATES = set('AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC'.split())


def country_code(value):
    value = str(value or '').strip().upper()
    return 'US' if value in ('US', 'USA', 'UNITED STATES', 'UNITED STATES OF AMERICA') else value or 'unknown'


def job_country(explicit, location):
    if explicit:
        return country_code(explicit)
    # Only infer from an unambiguous single location, not a global company board.
    location = str(location or '').strip()
    if re.search(r'\s(?:or|and)\s|[;/|]', location, re.I):
        return 'unknown'
    if re.search(r'\b(?:United States(?: of America)?|USA|US|U\.S\.)\s*$', location, re.I):
        return 'US'
    match = re.search(r',\s*([A-Z]{2})(?:\s*,?\s*US)?$', location)
    return 'US' if match and match.group(1) in US_STATES else 'unknown'


def posting_url(provider, slug, value, posting_id):
    """Require a direct HTTPS URL on the corresponding ATS, not a board homepage."""
    if not isinstance(value, str) or not value or any(ord(c) < 33 for c in value):
        return None
    try:
        u = urlsplit(value)
        if u.scheme != 'https' or u.hostname not in HOSTS[provider] or u.username or u.password or u.port not in (None, 443):
            return None
        parts = [p for p in u.path.split('/') if p]
        if not parts or parts[0].casefold() != slug.casefold():
            return None
        if provider == 'greenhouse':
            if len(parts) != 3 or parts[1] != 'jobs' or parts[2] != str(posting_id):
                return None
        elif len(parts) not in (2, 3) or (len(parts) == 3 and parts[2] != 'apply'):
            return None
        elif parts[1] != str(posting_id):
            return None
        return urlunsplit(('https', u.hostname, u.path.rstrip('/'), '', ''))
    except (ValueError, KeyError):
        return None


def get_items(provider, url, get=None):
    """Return only a complete, bounded snapshot. Errors leave the old catalog intact."""
    get = get or httpx.get
    if provider == 'lever':
        items = []; seen = set()
        for offset in range(0, 5000, 100):
            response = get(url, params={'skip': offset, 'limit': 100}, timeout=15, follow_redirects=False)
            response.raise_for_status(); page = response.json()
            if not isinstance(page, list) or len(page) > 100:
                raise ValueError('Invalid Lever snapshot')
            for row in page:
                if not isinstance(row, dict) or not row.get('id') or row['id'] in seen:
                    raise ValueError('Repeated or missing Lever posting identity')
                seen.add(row['id']); items.append(row)
            if len(page) < 100:
                return items
        raise ValueError('Lever pagination limit exceeded')
    response = get(url, timeout=15, follow_redirects=False)
    response.raise_for_status(); raw = response.json()
    if not isinstance(raw, dict) or not isinstance(raw.get('jobs'), list) or not all(isinstance(x, dict) for x in raw['jobs']):
        raise ValueError('Invalid board snapshot')
    if provider == 'greenhouse' and isinstance(raw.get('meta'), dict) and raw['meta'].get('total') != len(raw['jobs']):
        raise ValueError('Incomplete Greenhouse snapshot')
    return raw['jobs']


def compensation(provider, item, kind):
    """Use structured USD base-pay evidence only; never annualize an hourly wage."""
    ranges = []
    if provider == 'lever' and isinstance(item.get('salaryRange'), dict):
        r = item['salaryRange']; ranges = [(r.get('currency'), r.get('interval'), r.get('min'), r.get('max'))]
    elif provider == 'ashby':
        c = item.get('compensation') or {}
        if isinstance(c, dict):
            ranges = [(r.get('currencyCode'), r.get('interval'), r.get('minValue'), r.get('maxValue'))
                      for r in (c.get('summaryComponents') or []) if isinstance(r, dict) and r.get('compensationType') == 'Salary']
    expected = 'hour' if kind == 'internship' else 'year'
    aliases = {'hour': {'hour', 'hourly', 'per-hour', 'per-hour-wage', '1 hour'},
               'year': {'year', 'annual', 'per-year', 'per-year-salary', '1 year'}}
    if not ranges:
        return 'Not stated', None
    valid = []
    for currency, interval, low, high in ranges:
        if str(currency).upper() != 'USD' or str(interval).lower() not in aliases[expected]:
            return 'Not stated', None
        if any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) or n <= 0 for n in (low, high)) or low > high:
            return 'Not stated', None
        valid.append((low, high))
    low = min(x[0] for x in valid); high = max(x[1] for x in valid)
    return f'${low:,.2f}–${high:,.2f}/{expected}', low


def verify_application_page(job,get=None):
    """Conservative direct-page reachability check. HTTP 200 is not proof of an open form."""
    try:
        provider,slug,posting_id=job['id'].split(':',2)
        url=posting_url(provider,slug,job.get('url'),posting_id)
        if not url:return False
        response=(get or httpx.get)(url,timeout=12,follow_redirects=False)
        if response.status_code!=200:return False
        body=response.text[:500000].lower()
        return not any(x in body for x in ('this job is no longer available','this position is no longer available','this job has been closed','job not found'))
    except (httpx.HTTPError,ValueError,KeyError):return False
