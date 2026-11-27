"""Offline behavioral contract for S1–S3."""
from datetime import date
import importlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(SRC))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.p = importlib.import_module('github_contributions')

    def records(self):
        return [(date(2024, 1, 1), 0), (date(2024, 1, 2), 2),
                (date(2024, 1, 3), 4), (date(2024, 1, 4), 0)]

    def test_username_validation(self):
        for valid in ('octocat', 'user-123', 'A', 'a' * 39):
            self.assertEqual(self.p.validate_username(valid), valid)
        for bad in ('', '-user', 'user-', 'a--b', 'a/b', 'a?x=1', 'a_b', 'a' * 40, 'ü', ' a'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.p.validate_username(bad)

    def test_csv_parses_and_sorts_real_dates(self):
        rows = self.p.read_csv(io.StringIO('date,count\n2024-02-29,3\n2024-02-28,0\n'))
        self.assertEqual(rows, [(date(2024, 2, 28), 0), (date(2024, 2, 29), 3)])

    def test_invalid_csv_is_visible(self):
        for text in ('', 'date,total\n2024-01-01,1\n', 'date,count\n',
                     'date,count\n2023-02-29,2\n', 'date,count\n2024-01-01,-1\n',
                     'date,count\n2024-01-01,1.5\n', 'date,count\n2024-1-1,1\n',
                     'date,count\n2024-01-01,1,extra\n',
                     'date,count\n2024-01-01,1\n2024-01-01,2\n',
                     'date,count\n2024-01-01,1\n2024-01-03,2\n'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.p.read_csv(io.StringIO(text))

    def test_direct_records_reject_bad_counts_dates_duplicates_and_gaps(self):
        for rows in ([], [(date(2024, 1, 1), True)], [(date(2024, 1, 1), -1)],
                     [(date(2024, 1, 1), 1.0)], [('2024-01-01', 1)],
                     self.records() + [self.records()[0]], [self.records()[0], self.records()[2]]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.p.analyze(rows)
            with self.assertRaises(ValueError):
                self.p.render_calendar(rows)

    def test_legacy_html_counts_not_color_levels(self):
        html = '<svg><rect data-date="2024-01-01" data-count="0" data-level="0"/><rect data-date="2024-01-02" data-count="9" data-level="2"/></svg>'
        self.assertEqual(self.p.parse_html(html), [(date(2024, 1, 1), 0), (date(2024, 1, 2), 9)])

    def test_tooltip_html_with_grouped_counts(self):
        html = '''<table><td id="day1" data-date="2024-01-01" data-level="0"></td>
        <td id="day2" data-date="2024-01-02" data-level="4"></td></table>
        <tool-tip for="day2"><b>1,234 contributions</b> on January 2nd.</tool-tip>
        <tool-tip for="day1">No contributions on January 1st.</tool-tip>'''
        self.assertEqual(self.p.parse_html(html), [(date(2024, 1, 1), 0), (date(2024, 1, 2), 1234)])

    def test_unrecognized_missing_conflicting_or_incomplete_html_fails(self):
        cases = ['<html>Sign in</html>', '<td data-date="2024-01-01" data-level="3"></td>',
                 '<rect data-date="2024-01-01" data-count="-1"/>',
                 '<rect data-date="2024-01-01" data-count="0"/><rect data-date="2024-01-03" data-count="2"/>',
                 '<rect data-date="2024-01-01" data-count="0"/><rect data-date="2024-01-01" data-count="2"/>',
                 '<td id="d" data-date="2024-01-01" data-count="1"></td><tool-tip for="d">2 contributions on January 1.</tool-tip>',
                 '<td id="d" data-date="2024-01-01"></td><tool-tip for="d">12,34 contributions on January 1.</tool-tip>']
        for html in cases:
            with self.subTest(html=html), self.assertRaises(ValueError):
                self.p.parse_html(html)

    def test_fetch_uses_public_endpoint_and_checks_requested_coverage(self):
        html = b'<rect data-date="2024-01-01" data-count="7"/>'
        with patch.object(self.p, 'urlopen') as opened:
            opened.return_value.__enter__.return_value.read.return_value = html
            rows = self.p.fetch_public('octocat', date(2024, 1, 1), date(2024, 1, 1))
            request = opened.call_args.args[0]
            self.assertEqual(request.full_url, 'https://github.com/users/octocat/contributions?from=2024-01-01&to=2024-01-01')
            self.assertNotIn('Authorization', request.headers)
            self.assertGreater(opened.call_args.kwargs['timeout'], 0)
            self.assertEqual(rows, [(date(2024, 1, 1), 7)])
            with self.assertRaises(ValueError):
                self.p.fetch_public('octocat', date(2024, 1, 1), date(2024, 1, 2))
            opened.reset_mock()
            with self.assertRaises(ValueError):
                self.p.fetch_public('../bad', date(2024, 1, 1), date(2024, 1, 1))
            opened.assert_not_called()

    def test_invalid_fetch_intervals_never_open_network(self):
        with patch.object(self.p, 'urlopen') as opened:
            for start, end in ((date(2024, 1, 2), date(2024, 1, 1)),
                               (date(2023, 12, 31), date(2024, 1, 1)),
                               (date(9999, 1, 1), date(9999, 1, 2))):
                with self.subTest(start=start), self.assertRaises(ValueError):
                    self.p.fetch_public('octocat', start, end)
            opened.assert_not_called()

    def test_cli_invalid_fixture_does_not_write_outputs(self):
        with patch.object(Path, 'open', return_value=io.StringIO('date,count\n2024-01-01,-1\n')), \
             patch.object(Path, 'mkdir') as mkdir, patch.object(Path, 'write_text') as write, \
             patch('sys.stderr', new_callable=io.StringIO) as stderr:
            with self.assertRaises(SystemExit) as failure:
                self.p.main(['--csv', 'invalid.csv', '--output', 'unused'])
            self.assertEqual(failure.exception.code, 2)
            self.assertIn('nonnegative', stderr.getvalue())
            mkdir.assert_not_called()
            write.assert_not_called()

    def test_cli_help_runs_without_network_or_outputs(self):
        run = subprocess.run([sys.executable, '-B', str(SRC / 'github_contributions.py'), '--help'],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        for phrase in ('--username', '--csv', '--demo', 'undocumented scraping', 'productivity'):
            self.assertIn(phrase, run.stdout)

    def test_network_errors_are_visible(self):
        from urllib.error import URLError
        with patch.object(self.p, 'urlopen', side_effect=URLError('offline')):
            with self.assertRaisesRegex(ValueError, 'fetch'):
                self.p.fetch_public('octocat', date(2024, 1, 1), date(2024, 1, 2))

    def test_descriptive_statistics_use_all_observed_counts(self):
        stats = self.p.analyze(self.records())
        self.assertEqual(stats['days'], 4)
        self.assertEqual(stats['total'], 6)
        self.assertEqual(stats['active_days'], 2)
        self.assertEqual(stats['active_fraction'], 0.5)
        self.assertEqual(stats['mean'], 1.5)
        self.assertEqual(stats['median'], 1.0)
        self.assertEqual(stats['population_stddev'], (2.75 ** 0.5))
        self.assertEqual(stats['max_count'], 4)
        self.assertEqual(stats['peak_dates'], ['2024-01-03'])
        self.assertEqual(stats['longest_active_streak'], 2)
        self.assertEqual(stats['monthly_totals'], {'2024-01': 6})
        self.assertIn('not a measure of productivity', stats['interpretation'])

    def test_zero_single_day_and_month_boundary(self):
        zero = self.p.analyze([(date(2024, 1, 1), 0)])
        self.assertEqual(zero['population_stddev'], 0)
        self.assertEqual(zero['longest_active_streak'], 0)
        stats = self.p.analyze([(date(2024, 1, 31), 2), (date(2024, 2, 1), 2)])
        self.assertEqual(stats['monthly_totals'], {'2024-01': 2, '2024-02': 2})
        self.assertEqual(len(stats['peak_dates']), 2)

    def test_calendar_is_green_and_contains_exactly_observed_days(self):
        import xml.etree.ElementTree as ET
        svg = ET.fromstring(self.p.render_calendar(self.records(), title='<unsafe & title>'))
        ns = {'s': 'http://www.w3.org/2000/svg'}
        cells = svg.findall('.//s:rect[@data-date]', ns)
        self.assertEqual([(c.attrib['data-date'], int(c.attrib['data-count'])) for c in cells],
                         [(d.isoformat(), n) for d, n in self.records()])
        self.assertEqual(len({c.attrib['fill'] for c in cells}), 3)
        self.assertEqual(cells[-1].attrib['fill'], cells[0].attrib['fill'])
        self.assertEqual(cells[0].attrib['x'], cells[1].attrib['x'])
        self.assertNotEqual(cells[0].attrib['y'], cells[1].attrib['y'])
        self.assertIn('<unsafe & title>', ''.join(svg.itertext()))

    def test_demo_is_deterministic_full_leap_year(self):
        first = self.p.demo_data(2024)
        self.assertEqual(first, self.p.demo_data(2024))
        self.assertEqual(len(first), 366)
        self.assertEqual(first[0][0], date(2024, 1, 1))
        self.assertEqual(first[-1][0], date(2024, 12, 31))
        self.p.analyze(first)

    def test_cli_demo_and_fixture_produce_same_data_outputs(self):
        for args, expected in ((['--csv', 'fixture.csv'], 3), (['--demo', '--year', '2024'], None)):
            outputs = {}
            def capture(path, content, **kwargs):
                outputs[path.name] = content
            with patch.object(Path, 'mkdir'), patch.object(Path, 'write_text', capture), \
                 patch.object(Path, 'open', return_value=io.StringIO('date,count\n2024-01-01,0\n2024-01-02,3\n')), \
                 patch('sys.stdout', new_callable=io.StringIO) as stdout:
                self.assertEqual(self.p.main([*args, '--output', 'unused']), 0)
            stats = json.loads(outputs['analysis.json'])
            rows = self.p.read_csv(io.StringIO(outputs['counts.csv']))
            self.assertEqual(stats, self.p.analyze(rows))
            self.assertEqual(outputs['calendar.svg'], self.p.render_calendar(rows))
            if expected is not None:
                self.assertEqual(stats['total'], expected)
            else:
                self.assertIn('synthetic', stdout.getvalue().lower())


if __name__ == '__main__':
    unittest.main()
