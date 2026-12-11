import tempfile, unittest, json, io, urllib.error
from csv import DictReader
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
import shift_corpus_engine as e
from network_manager import NetworkController
from test_connection_recovery import Response
from test_resume_checkpoint import args, candidate_page, load_docs

class LogDrivenTests(unittest.TestCase):
    def test_intermittent_422_does_not_lock_maximum(self):
        n=NetworkController()
        for outcome in ['ok','ok','server_timeout','server_timeout','server_timeout','ok','server_timeout','ok','server_timeout','ok','server_timeout','ok','ok']:
            n.record('comments',outcome,0)
            self.assertEqual(n.timeout,30)
        self.assertLessEqual(n.interval,8)
        for _ in range(4):n.record('comments','server_timeout',0)
        self.assertEqual(n.interval,30)
        for _ in range(8):n.record('comments','ok',0)
        self.assertEqual(n.interval,1)
    def test_422_honors_server_delay_and_keeps_socket_timeout(self):
        e.NETWORK=NetworkController()
        err=urllib.error.HTTPError('https://example.invalid',422,'timeout',{'Retry-After':'45'},io.BytesIO(b'{"error":"Timeout. Maybe slow down a bit"}'))
        with patch.object(e.urllib.request,'urlopen',side_effect=[err,Response(b'{"data":[]}')]) as api,patch.object(e.time,'sleep') as sleep:
            e.fetch_page([('limit','100')],1)
            self.assertIn(unittest.mock.call(45),sleep.call_args_list)
            self.assertEqual([c.kwargs['timeout'] for c in api.call_args_list],[30,30])
            self.assertEqual(api.call_args_list[0].args[0].full_url,api.call_args_list[1].args[0].full_url)
    def test_422_with_millisecond_reset_at_retries_after_40_seconds(self):
        e.NETWORK = NetworkController()
        error = urllib.error.HTTPError(
            'https://example.invalid', 422, 'timeout',
            {'X-RateLimit-Reset-At': '1796923620000'},
            io.BytesIO(b'{"error":"Timeout. Maybe slow down a bit"}'),
        )
        with (
            patch('network_manager.time.time', return_value=1796923580),
            patch.object(e.urllib.request, 'urlopen', side_effect=[error, Response(b'{"data":[]}')]) as api,
            patch.object(e.time, 'sleep') as sleep,
        ):
            self.assertEqual(e.fetch_page([('limit', '100')], 1), [])
            self.assertEqual(sleep.call_args_list[0].args, (40,))
            self.assertEqual(api.call_count, 2)
            self.assertEqual(api.call_args_list[0].args[0].full_url, api.call_args_list[1].args[0].full_url)
    def test_exhausted_limit_on_success_honors_millisecond_reset(self):
        e.NETWORK = NetworkController()
        response = Response(b'{"data":[]}')
        response.headers = {'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset-At': '1796923620000'}
        with (
            patch('network_manager.time.time', return_value=1796923580),
            patch.object(e.urllib.request, 'urlopen', return_value=response) as api,
            patch.object(e.time, 'sleep') as sleep,
        ):
            self.assertEqual(e.fetch_page([('limit', '100')], 1), [])
            api.assert_called_once()
            sleep.assert_called_once_with(40)
    def test_excessive_retry_after_pauses_without_sleeping(self):
        e.NETWORK = NetworkController()
        error = urllib.error.HTTPError(
            'https://example.invalid', 429, 'limited',
            {'Retry-After': '1795126696416'}, io.BytesIO(b'{"error":"Rate limit"}'),
        )
        with (
            patch.object(e.urllib.request, 'urlopen', side_effect=error) as api,
            patch.object(e.time, 'sleep') as sleep,
        ):
            with self.assertRaisesRegex(e.ApiError, 'Collection paused') as raised:
                e.fetch_page([('limit', '100')], 1)
            self.assertFalse(raised.exception.retryable)
            self.assertEqual(e.NETWORK.summary()['rate_limits'], 1)
            api.assert_called_once()
            sleep.assert_not_called()

    def test_repeated_query_timeout_staggers_past_reset_boundary(self):
        e.NETWORK = NetworkController()
        errors = [urllib.error.HTTPError(
            'https://example.invalid', 422, 'timeout',
            {'X-RateLimit-Reset': '59'}, io.BytesIO(b'{"error":"Timeout"}'),
        ) for _ in range(2)]
        with (
            patch.object(e.urllib.request, 'urlopen', side_effect=[*errors, Response(b'{"data":[]}')]),
            patch.object(e.time, 'sleep') as sleep,
            patch.object(e.NETWORK, 'before'),
        ):
            self.assertEqual(e.fetch_page([('limit', '100')], 1), [])
            self.assertEqual([call.args[0] for call in sleep.call_args_list], [59, 61])

    def test_resume_restores_pacing_and_unfinished_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = NetworkController(tmp)
            original.record('comments', 'server_timeout', 0, wait=59)
            with (Path(tmp) / 'network_events.csv').open() as stream:
                event = next(DictReader(stream))
            recorded_at = datetime.fromisoformat(event['utc']).timestamp()
            resumed = NetworkController(tmp)
            self.assertEqual(resumed.interval, original.interval)
            with (
                patch('network_manager.time.time', return_value=recorded_at + 39),
                patch('network_manager.time.sleep') as sleep,
            ):
                resumed.before()
                sleep.assert_called_once_with(20)

    def test_resume_ignores_legacy_timestamp_overflow_in_wait_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            NetworkController(tmp).record('comments', 'server_timeout', 0, wait=1795126696416)
            resumed = NetworkController(tmp)
            with patch('network_manager.time.sleep') as sleep:
                resumed.before()
                sleep.assert_not_called()

    def test_terminal_timeout_records_pending_cooldown_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            e.NETWORK = NetworkController(tmp)
            errors = [urllib.error.HTTPError(
                'https://example.invalid', 422, 'timeout', {'Retry-After': '60'},
                io.BytesIO(b'{"error":"Timeout"}'),
            ) for _ in range(5)]
            with (
                patch.object(e.urllib.request, 'urlopen', side_effect=errors),
                patch.object(e.time, 'sleep') as sleep,
                patch.object(e.NETWORK, 'before'),
            ):
                with self.assertRaises(e.ApiError):
                    e.fetch_page([('limit', '100')], 1)
            self.assertEqual(sleep.call_count, 4)
            with (Path(tmp) / 'network_events.csv').open() as stream:
                pending = list(DictReader(stream))[-1]
            self.assertEqual(pending['outcome'], 'pending_cooldown')
            self.assertEqual(float(pending['wait_seconds']), 60)
            self.assertEqual(e.NETWORK.summary()['requests'], 5)
            self.assertEqual(e.NETWORK.summary()['retry_wait_seconds'], 240)
    def test_retry_only_failed_request_and_identical_corpus(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(e.time,'sleep'):
            clean=Path(tmp)/'clean';recover=Path(tmp)/'recover';calls=[]
            with patch.object(e,'fetch_page',side_effect=candidate_page):self.assertEqual(e.main(args(clean)),0)
            def interrupted(params,delay):
                calls.append(params)
                if len(calls)==4:raise e.ApiError('temporary',retryable=True)
                return candidate_page(params,delay)
            with patch.object(e,'fetch_page',side_effect=interrupted): self.assertEqual(e.main(args(recover)),0)
            self.assertEqual(len(calls),7)
            self.assertEqual(calls[3],calls[4])
            self.assertEqual(load_docs(clean),load_docs(recover))
    def test_report_fresh_after_success(self):
        with tempfile.TemporaryDirectory() as tmp:
            n=NetworkController(tmp); n.record('comments','server_timeout',0);n.record('comments','ok',0);n.record('pacing','pace_wait',0,wait=3)
            r=json.loads((Path(tmp)/'network_report.json').read_text()); self.assertEqual(r['requests'],2);self.assertEqual(r['successful'],1);self.assertEqual(r['pacing_wait_seconds'],3)
    def test_network_summary_restores_cumulative_counts_and_percentiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            controller = NetworkController(tmp)
            with patch('network_manager.time.monotonic', return_value=10):
                controller.record('comments', 'ok', 6, attempt=1)
                controller.record('comments', 'ok', 8)
                controller.record('comments', 'server_timeout', 9, wait=5)
                controller.record('pacing', 'pace_wait', 10, wait=0.5)
                controller.record('posts', 'cache_hit', 10)
            report = NetworkController(tmp).summary()
            self.assertEqual(report['requests'], 3)
            self.assertEqual(report['retries'], 1)
            self.assertEqual(report['timeouts'], 1)
            self.assertEqual(report['median_success_seconds'], 3)
            self.assertEqual(report['p95_success_seconds'], 4)
            self.assertEqual(report['scheduled_wait_seconds'], 5.5)
            self.assertEqual(report['pacing_wait_seconds'], 0.5)
            self.assertEqual(report['request_elapsed_seconds'], 7)
            self.assertEqual(report['retry_wait_seconds'], 5)
            self.assertEqual(report['cache_hits'], 1)

    def test_sample_page_size_is_recorded_and_cannot_change_on_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            with patch.object(e, 'fetch_page', side_effect=candidate_page) as api:
                self.assertEqual(e.main(args(out, '--sample-page-size', '25')), 0)
            self.assertTrue(all(dict(call.args[0])['limit'] == '25' for call in api.call_args_list))
            query = out / 'query.json'
            self.assertEqual(json.loads(query.read_text())['filters']['samplePageSize'], 25)
            self.assertEqual(e.parse_args(['--from-json', str(query)]).sample_page_size, 25)
            with patch.object(e, 'fetch_page') as api:
                self.assertEqual(e.main(args(out, '--resume')), 2)
                api.assert_not_called()

    def test_old_113_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(e.time,'sleep'):
            out=Path(tmp); calls=[]
            def interrupted(params,delay):
                calls.append(params)
                if len(calls)==3:raise KeyboardInterrupt
                return candidate_page(params,delay)
            with patch.object(e,'fetch_page',side_effect=interrupted):
                with self.assertRaises(KeyboardInterrupt): e.main(args(out))
            p=out/'checkpoints'/'settings.json';d=json.loads(p.read_text());d['engine_version']='1.1.3'
            del d['settings']['sample_page_size']
            d['settings']['delay'] = 0
            p.write_text(json.dumps(d))
            with patch.object(e,'fetch_page',side_effect=candidate_page) as api:
                self.assertEqual(e.main(args(out,'--resume','--delay','4')),0);self.assertEqual(api.call_count,4)
if __name__=='__main__':unittest.main()
