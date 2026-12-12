from collections import Counter
from contextlib import redirect_stdout
from datetime import date, timedelta
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import collect_sources as collector
from benchmark_sources import ARCTIC, PULLPUSH, Probe, anchor
from shift_corpus_dual_gui import DualApp, TEXT


class DualRetryTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.output = Path(scratch.name)
        self.days = [date(2023, 5, 1) + timedelta(days=i) for i in range(4)]
        self.by_anchor = {anchor(day, 1)[0]: day for day in self.days}
        self.calls = Counter()
        self.instances = {}

    def sample(self, start):
        return Probe('ok', comments=[
            {'id': f'{start}-{i}', 'body': f'{start} comment {i} for this test'}
            for i in range(3)
        ])

    def run_collection(self, fetch, **kwargs):
        test = self

        def mock_fetch(archive, start, end):
            day = test.by_anchor[start]
            key = (archive.name, day)
            archive_set = test.instances.setdefault(archive.name, archive)
            test.assertIs(archive, archive_set)
            test.calls[key] += 1
            return fetch(archive.name, day, test.calls[key], start)

        with patch.object(collector.Archive, 'fetch', mock_fetch), redirect_stdout(io.StringIO()):
            return collector.collect(self.days, self.days[0], 1, 'arctic-first', self.output,
                                     kwargs.get('budget', 0), kwargs.get('resume', False), 25,
                                     kwargs.get('offline', False))

    def test_retries_only_failed_sources_and_reports_final_coverage(self):
        full, recovered_primary, recovered_fallback, valid_empty = self.days

        def fetch(source, day, attempt, start):
            if day == full or (day, source, attempt) in (
                (recovered_primary, ARCTIC, 2), (recovered_fallback, PULLPUSH, 2),
            ):
                return self.sample(start)
            if day == valid_empty:
                return Probe('empty_or_filtered')
            return Probe('http_422' if source == ARCTIC else 'timeout')

        selected, audit, _, requests, report, _ = self.run_collection(fetch)
        self.assertEqual([day['retained'] for day in audit], [3, 3, 3, 0])
        self.assertEqual({source for _, day, source, _ in selected if day == recovered_fallback}, {PULLPUSH})
        self.assertEqual(self.calls, Counter({
            (ARCTIC, full): 1,
            (ARCTIC, recovered_primary): 2, (PULLPUSH, recovered_primary): 1,
            (ARCTIC, recovered_fallback): 2, (PULLPUSH, recovered_fallback): 2,
            (ARCTIC, valid_empty): 1, (PULLPUSH, valid_empty): 1,
        }))
        self.assertEqual(len(requests), 10)
        self.assertEqual(report['first_pass_under_quota_days'], 3)
        self.assertEqual(report['first_pass_retryable_days'], 2)
        self.assertEqual(report['retried_days'], 2)
        self.assertEqual(report['live_requests'], 3)
        self.assertEqual(report['recovered_days'], 2)
        self.assertEqual(report['remaining_under_quota_dates'], [valid_empty.isoformat()])

    def test_offline_rebuild_reuses_legacy_candidate_cache(self):
        full = self.days[0]
        for day in self.days:
            path = self.output / 'candidate_pages' / ARCTIC / f'{day}.json'
            probe = self.sample(anchor(day, 1)[0]) if day == full else Probe('timeout')
            collector.engine.atomic_json(path, {'probe': vars(probe), 'finished_at': 0, 'cooldown': 0})

        def no_network(*_):
            self.fail('Offline re-export attempted a live request')

        _, audit, _, requests, report, _ = self.run_collection(no_network, resume=True, offline=True)
        self.assertEqual([day['retained'] for day in audit], [3, 0, 0, 0])
        self.assertEqual(requests, [])
        self.assertEqual(report['retried_days'], 0)

    def test_budget_expiration_does_not_count_as_a_retried_day(self):
        def no_network(*_):
            self.fail('Request started after budget expired')

        _, _, _, requests, report, _ = self.run_collection(no_network, budget=1)
        self.assertEqual(requests, [])
        self.assertEqual(report['retried_dates'], [])
        self.assertEqual(report['remaining_under_quota_days'], len(self.days))

    def test_completion_dialog_uses_report_counts(self):
        app = Mock()
        app.last_run_dir = self.output
        app.offline_run = False
        app.t.side_effect = lambda key, **values: TEXT['zh'][key].format(**values)
        (self.output / 'collection_report.json').write_text(json.dumps({
            'dates_requested': 4, 'comments': 6, 'full_days': 2,
            'automatic_retry': {
                'first_pass_under_quota_days': 3, 'first_pass_retryable_days': 3,
                'retried_days': 2, 'live_requests': 3, 'recovered_days': 1,
                'remaining_under_quota_days': 2, 'remaining_zero_comment_days': 1,
            },
        }), encoding='utf-8')
        with patch('shift_corpus_dual_gui.messagebox.showinfo') as dialog:
            DualApp._show_report(app, notify=False)
            dialog.assert_not_called()
            DualApp._show_report(app, notify=True)
            dialog.assert_called_once()
            message = dialog.call_args.args[1]
            self.assertIn('首轮未达标：3 天', message)
            self.assertIn('实际自动补跑：2 天', message)
            self.assertIn('补跑后达标：1 天', message)
            self.assertIn('最终仍未达标：2 天', message)
        app._status.assert_called_with('completed_with_gaps')


if __name__ == '__main__':
    unittest.main()
