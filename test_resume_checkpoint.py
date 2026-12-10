"""Offline integration tests: same seed, same candidate data, interrupted runs."""
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import shift_corpus_engine as e
from test_connection_recovery import Response

START='2022-05-01'
END='2022-05-03'
PERIOD=f'{START}_{END}'

def candidate_page(params, delay):
    values=dict(params)
    after=int(values['after'])
    before=int(values['before'])
    ts=after+1
    if ts>=before:
        return []
    date=datetime.fromtimestamp(ts, timezone.utc).strftime('%Y%m%d')
    return [e.slim({'id':f'c{ts}{i}', 'body':f'The sample text from {date} at {ts} variant {i}.',
                    'author':'tester','subreddit':'politics','created_utc':ts,'link_id':'t3_p1',
                    'parent_id':'t3_p1','score':1}) for i in range(5)]


def args(out, *extra):
    return ['--subreddit','politics','--after',START,'--before',END,'--half',
            '--period-days','3','--stratified-sample','--sample-per-period','6',
            '--near-dup','--seed','1','--out',str(out),'--delay','0',*extra]


def load_docs(out):
    return [json.loads(line) for line in (out / f'{PERIOD}.jsonl').read_text().splitlines()]


class CheckpointTests(unittest.TestCase):
    def test_timeout_payload_recovers(self):
        with patch.object(e.urllib.request,'urlopen',side_effect=[Response(b'{"error":"query timed out"}'),Response(b'{"data":[]}')]) as api, patch.object(e.time,'sleep'):
            self.assertEqual(e.fetch_page([('limit','1')],1),[])
            self.assertEqual(api.call_count,2)

    def test_permanent_error_not_retried(self):
        exc=urllib.error.HTTPError('https://example.invalid',403,'Forbidden',{},None)
        with patch.object(e.urllib.request,'urlopen',side_effect=exc) as api,patch.object(e.time,'sleep'):
            with self.assertRaises(e.ApiError) as err:
                e.fetch_page([('limit','1')],1)
            self.assertFalse(err.exception.retryable)
            self.assertEqual(api.call_count,1)

    def test_interrupted_day_is_replayed_without_previous_days(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(e.time,'sleep'):
            base=Path(tmp); clean=base/'clean'; interrupted=base/'interrupted'
            with patch.object(e,'fetch_page',side_effect=candidate_page):
                self.assertEqual(e.main(args(clean)),0)
            calls=[]
            def interrupted_page(params, delay):
                calls.append(params)
                if len(calls)==4:
                    raise KeyboardInterrupt
                return candidate_page(params, delay)
            with patch.object(e,'fetch_page',side_effect=interrupted_page):
                with self.assertRaises(KeyboardInterrupt):
                    e.main(args(interrupted))
            cp=interrupted/'checkpoints'/PERIOD
            self.assertTrue((cp/f'{START}.json').exists())
            self.assertFalse((cp/'2022-05-02.json').exists())
            self.assertFalse((interrupted/'query.json').exists())
            original=(cp/f'{START}.json').read_bytes()
            with patch.object(e,'fetch_page',side_effect=candidate_page) as api:
                self.assertEqual(e.main(args(interrupted,'--resume')),0)
                self.assertEqual(api.call_count,4)
                self.assertTrue(all(int(dict(c.args[0])['after'])>=int(datetime(2022,5,2,tzinfo=timezone.utc).timestamp())-1 for c in api.call_args_list))
            self.assertEqual(original,(cp/f'{START}.json').read_bytes())
            self.assertEqual(load_docs(clean), load_docs(interrupted))
            self.assertTrue((interrupted/'checkpoints'/'completed.json').is_file())
            self.assertEqual(len({row['id'] for row in load_docs(interrupted)}),len(load_docs(interrupted)))
            with patch.object(e,'fetch_page',side_effect=AssertionError('completed run fetched again')):
                self.assertEqual(e.main(args(interrupted,'--resume')),0)

    def test_day_retries_automatically_and_never_commits_partial_day(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(e.time,'sleep') as sleep:
            out=Path(tmp); calls=[]
            def temporary(params, delay):
                calls.append(params)
                if len(calls)==4:
                    self.assertFalse((out/'checkpoints'/PERIOD/'2022-05-02.json').exists())
                    raise e.ApiError('timeout',retryable=True)
                return candidate_page(params,delay)
            with patch.object(e,'fetch_page',side_effect=temporary):
                self.assertEqual(e.main(args(out)),0)
            self.assertIn(unittest.mock.call(60),sleep.call_args_list)
            self.assertEqual(len(load_docs(out)),6)
            self.assertEqual(len(list((out/'checkpoints'/PERIOD).glob('2022-*.json'))),3)

    def test_persistent_outage_preserves_days_and_rejects_changed_seed(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(e.time,'sleep'):
            out=Path(tmp); count=0
            def outage(params, delay):
                nonlocal count
                count+=1
                if count>2:
                    raise e.ApiError('timeout',retryable=True)
                return candidate_page(params,delay)
            with patch.object(e,'fetch_page',side_effect=outage):
                self.assertEqual(e.main(args(out)),2)
            self.assertEqual(count,6) # first day, then 4 cycles on first slot of next day
            self.assertTrue((out/'checkpoints'/PERIOD/f'{START}.json').is_file())
            self.assertFalse((out/'query.json').exists())
            with patch.object(e,'fetch_page',side_effect=AssertionError('wrong seed fetched')):
                self.assertEqual(e.main(args(out,'--resume','--seed','2')),2)
                self.assertEqual(e.main(args(out)),2)
            with patch.object(e,'fetch_page',side_effect=candidate_page) as api:
                self.assertEqual(e.main(args(out,'--resume')),0)
                self.assertEqual(api.call_count,4)

    def test_parent_context_failure_preserves_all_daily_samples(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(e.time,'sleep'):
            out=Path(tmp)
            with patch.object(e,'fetch_page',side_effect=candidate_page),patch.object(e,'fetch_post_batch',side_effect=e.ApiError('timeout',retryable=True)):
                self.assertEqual(e.main(args(out,'--with-posts')),2)
            self.assertEqual(len(list((out/'checkpoints'/PERIOD).glob('2022-*.json'))),3)
            self.assertFalse((out/'query.json').exists())
            with patch.object(e,'fetch_page',side_effect=AssertionError('already saved')),patch.object(e,'fetch_post_batch',return_value=[]):
                self.assertEqual(e.main(args(out,'--resume','--with-posts')),0)
            self.assertEqual(len(load_docs(out)),6)

    def test_empty_day_is_checkpointed_and_not_retried(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(e.time,'sleep'):
            out=Path(tmp)
            def empty_first(params, delay):
                if int(dict(params)['after']) < int(datetime(2022,5,2,tzinfo=timezone.utc).timestamp())-1:
                    return []
                raise e.ApiError('forbidden',403)
            with patch.object(e,'fetch_page',side_effect=empty_first):
                self.assertEqual(e.main(args(out)),2)
            cp=out/'checkpoints'/PERIOD/f'{START}.json'
            self.assertEqual(json.loads(cp.read_text())['rows'],[])
            with patch.object(e,'fetch_page',side_effect=candidate_page) as api:
                self.assertEqual(e.main(args(out,'--resume')),0)
                self.assertEqual(api.call_count,4)
            self.assertEqual(len(load_docs(out)),4)

    def test_run_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            with e.run_lock(Path(tmp)):
                with self.assertRaises(RuntimeError):
                    with e.run_lock(Path(tmp)):
                        pass
            with e.run_lock(Path(tmp)):
                pass


if __name__=='__main__':
    unittest.main()
