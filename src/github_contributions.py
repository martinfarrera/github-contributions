"""Dependency-free descriptive analysis of publicly visible contribution counts.

Source assumption (not live-verified): GitHub serves public profile HTML at
https://github.com/users/{username}/contributions?from=YYYY-MM-DD&to=YYYY-MM-DD.
This is an undocumented scraping interface, not a stable API. We recognize
legacy data-count attributes and English tool-tip text linked by element ID;
color data-level values are never treated as counts. Markup, language, access
restrictions, and rate limits can change. No third-party service or token is used.
Publicly displayed totals may include anonymized private activity if the profile
owner enables it; they are not necessarily counts of public-repository commits.
Contribution eligibility is GitHub-defined. Counts describe activity, not value,
quality, hours worked, or productivity. Missing dates are errors, never zeros.
CSV coverage is its explicit first-to-last interval; external endpoints must
cover the entire requested interval. Demo observations are explicitly synthetic.

Run: python3 -B src/github_contributions.py --demo --year 2024 --output output
Or:  python3 -B src/github_contributions.py --csv data.csv --output output
Live lookup (network): replace --demo with --username octocat.
"""
import argparse
import csv
from datetime import date, timedelta
from html import escape
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import statistics
from urllib.error import URLError
from urllib.request import Request, urlopen


INTERPRETATION = 'Contribution activity is a descriptive signal, not a measure of productivity.'
COLORS = ('#ebedf0', '#9be9a8', '#40c463', '#30a14e', '#216e39')


def validate_username(username):
    if not isinstance(username, str) or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?', username) or '--' in username:
        raise ValueError('Invalid GitHub username: use 1–39 alphanumeric characters or single internal hyphens')
    return username


def _date(text):
    if not isinstance(text, str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', text):
        raise ValueError('Dates must be YYYY-MM-DD')
    return date.fromisoformat(text)


def _count(text):
    if not isinstance(text, str) or not re.fullmatch(r'[0-9]+', text):
        raise ValueError('Counts must be nonnegative integers')
    return int(text)


def validate_records(records):
    rows = list(records)
    if not rows:
        raise ValueError('No daily observations found')
    for day, count in rows:
        if type(day) is not date or type(count) is not int or count < 0:
            raise ValueError('Each observation needs a date and a nonnegative integer count')
    rows.sort()
    for previous, current in zip(rows, rows[1:]):
        if (current[0] - previous[0]).days != 1:
            raise ValueError('Duplicate or missing dates: observations must form a complete daily interval')
    return rows


def read_csv(stream):
    reader = csv.DictReader(stream, strict=True)
    if reader.fieldnames != ['date', 'count']:
        raise ValueError('CSV header must be exactly date,count')
    rows = []
    try:
        for row in reader:
            if set(row) != {'date', 'count'}:
                raise ValueError('Unexpected CSV fields')
            rows.append((_date(row['date']), _count(row['count'])))
    except csv.Error as exc:
        raise ValueError(f'Malformed CSV: {exc}') from exc
    return validate_records(rows)


class _ContributionHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cells = []
        self.tips = {}
        self.target = None
        self.parts = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'data-date' in attrs:
            self.cells.append(attrs)
        if tag == 'tool-tip':
            if self.target is not None:
                raise ValueError('Nested contribution tooltips')
            self.target = attrs.get('for')
            self.parts = []

    def handle_data(self, data):
        if self.target is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == 'tool-tip' and self.target is not None:
            if self.target in self.tips:
                raise ValueError('Duplicate contribution tooltip')
            self.tips[self.target] = ' '.join(''.join(self.parts).split())
            self.target = None


def parse_html(html):
    parser = _ContributionHTML()
    parser.feed(html)
    parser.close()
    if parser.target is not None:
        raise ValueError('Unclosed contribution tooltip')
    rows = []
    ids = set()
    for cell in parser.cells:
        day = _date(cell['data-date'])
        identifier = cell.get('id')
        if identifier:
            if identifier in ids:
                raise ValueError('Duplicate contribution element ID')
            ids.add(identifier)
        counts = []
        if 'data-count' in cell:
            counts.append(_count(cell['data-count']))
        if identifier in parser.tips:
            match = re.match(r'^(No|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+) contributions?\s+on\s+', parser.tips[identifier])
            if not match:
                raise ValueError('Unrecognized English contribution tooltip')
            token = match.group(1)
            counts.append(0 if token == 'No' else int(token.replace(',', '')))
        if not counts or len(set(counts)) != 1:
            raise ValueError(f'Missing or conflicting exact count for {day}; color levels are not counts')
        rows.append((day, counts[0]))
    return validate_records(rows)


def fetch_public(username, start, end):
    validate_username(username)
    if type(start) is not date or type(end) is not date or start > end or start.year != end.year or end > date.today():
        raise ValueError('Request a nonfuture interval within one calendar year')
    url = f'https://github.com/users/{username}/contributions?from={start.isoformat()}&to={end.isoformat()}'
    request = Request(url, headers={'User-Agent': 'github-contributions-data-science/1.0', 'Accept-Language': 'en-US', 'Accept': 'text/html'})
    try:
        with urlopen(request, timeout=20) as response:
            raw = response.read(5_000_001)
        if len(raw) > 5_000_000:
            raise ValueError('Contribution HTML exceeds 5 MB limit')
        rows = parse_html(raw.decode('utf-8'))
    except (URLError, OSError, UnicodeError) as exc:
        raise ValueError(f'Could not fetch public contribution HTML: {exc}') from exc
    selected = validate_records([(day, count) for day, count in rows if start <= day <= end])
    if selected[0][0] != start or selected[-1][0] != end:
        raise ValueError('Public source does not cover the requested interval')
    return selected


def analyze(records):
    rows = validate_records(records)
    counts = [count for _, count in rows]
    monthly = {}
    longest = streak = 0
    for day, count in rows:
        month = day.strftime('%Y-%m')
        monthly[month] = monthly.get(month, 0) + count
        streak = streak + 1 if count else 0
        longest = max(longest, streak)
    active = sum(count > 0 for count in counts)
    peak = max(counts)
    return {
        'start_date': rows[0][0].isoformat(), 'end_date': rows[-1][0].isoformat(),
        'days': len(rows), 'total': sum(counts), 'active_days': active,
        'active_fraction': active / len(rows), 'mean': statistics.mean(counts),
        'median': statistics.median(counts), 'population_stddev': statistics.pstdev(counts),
        'max_count': peak, 'peak_dates': [day.isoformat() for day, count in rows if count == peak],
        'longest_active_streak': longest, 'monthly_totals': monthly,
        'interpretation': INTERPRETATION,
    }


def render_calendar(records, title='Contribution calendar'):
    rows = validate_records(records)
    # Sunday-first rows; leading/trailing unobserved dates have no cells.
    offset = (rows[0][0].weekday() + 1) % 7
    weeks = (offset + (rows[-1][0] - rows[0][0]).days) // 7 + 1
    width = max(660, 65 + weeks * 14)
    peak = max(count for _, count in rows)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="210" viewBox="0 0 {width} 210" role="img" aria-labelledby="title description">',
             f'<title id="title">{escape(title)}</title>',
             f'<desc id="description">{INTERPRETATION} Only observed dates are drawn.</desc>',
             f'<text x="10" y="20" font-family="sans-serif" font-size="16">{escape(title)}</text>']
    for index, label in enumerate(('Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat')):
        parts.append(f'<text x="10" y="{56 + index * 14}" font-family="sans-serif" font-size="10">{label}</text>')
    for day, count in rows:
        position = offset + (day - rows[0][0]).days
        column, weekday = divmod(position, 7)
        level = 0 if count == 0 else max(1, (count * 4 + peak - 1) // peak)
        parts.append(f'<rect x="{55 + column * 14}" y="{46 + weekday * 14}" width="11" height="11" rx="2" fill="{COLORS[level]}" data-date="{day.isoformat()}" data-count="{count}"><title>{day.isoformat()}: {count} contributions</title></rect>')
    parts.append('<text x="10" y="165" font-family="sans-serif" font-size="11">Color: zero is gray; four green bins relative to the observed maximum.</text>')
    parts.append(f'<text x="10" y="185" font-family="sans-serif" font-size="11">{INTERPRETATION}</text></svg>')
    return '\n'.join(parts) + '\n'


def demo_data(year):
    start, end = date(year, 1, 1), date(year, 12, 31)
    return [(start + timedelta(days=i), (i * 17 + i // 7) % 13 if i % 5 else 0)
            for i in range((end - start).days + 1)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--username', help='Fetch public GitHub profile HTML (network required)')
    source.add_argument('--csv', type=Path, help='Local CSV with date,count header and contiguous dates')
    source.add_argument('--demo', action='store_true', help='Use deterministic synthetic data')
    parser.add_argument('--year', type=int, default=date.today().year, help='Calendar year for demo or public lookup (default: current year)')
    parser.add_argument('--output', type=Path, required=True, help='Directory for counts.csv, analysis.json, calendar.svg, and provenance.json')
    args = parser.parse_args(argv)
    try:
        if args.csv:
            with args.csv.open(encoding='utf-8', newline='') as stream:
                rows = read_csv(stream)
            provenance = {'source': 'local CSV', 'path': str(args.csv)}
        elif args.demo:
            rows = demo_data(args.year)
            provenance = {'source': 'synthetic deterministic demo', 'year': args.year}
        else:
            start = date(args.year, 1, 1)
            end = min(date(args.year, 12, 31), date.today())
            rows = fetch_public(args.username, start, end)
            provenance = {'source': 'GitHub public profile HTML (scraped, undocumented)',
                          'username': args.username, 'from': start.isoformat(), 'to': end.isoformat()}
        stats = analyze(rows)
        calendar = render_calendar(rows)
        stream = io.StringIO(newline='')
        writer = csv.writer(stream, lineterminator='\n')
        writer.writerow(['date', 'count'])
        writer.writerows((day.isoformat(), count) for day, count in rows)
        args.output.mkdir(parents=True, exist_ok=True)
        for name, content in {'counts.csv': stream.getvalue(), 'analysis.json': json.dumps(stats, indent=2) + '\n',
                              'calendar.svg': calendar, 'provenance.json': json.dumps(provenance, indent=2) + '\n'}.items():
            (args.output / name).write_text(content, encoding='utf-8')
        print(f"{provenance['source']}: {stats['days']} observed days; {stats['total']} contributions. Output: {args.output}")
        return 0
    except (ValueError, OSError) as exc:
        parser.exit(2, f'error: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())
