"""Offline tests for v1.1.3, no real network or waiting."""
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import shift_corpus_engine as e
from network_manager import NetworkController, server_wait
from test_connection_recovery import Response
from test_resume_checkpoint import args, candidate_page, load_docs, PERIOD

class NetworkTests(unittest.TestCase):
    def setUp(self): e.NETWORK=NetworkController()
    def test_reset_header_seconds_and_absolute(self):
        with patch('network_manager.time.time',return_value=1000):
            self.assertEqual(server_wait({'X-RateLimit-Reset':'30','X-RateLimit-Reset-At':'1045','Retry-After':'15'}),45)
    def test_429_wait_and_dynamic_timeout(self):
        err=urllib.error.HTTPError('https://example.invalid',429,'limited',{'X-RateLimit-Reset':'75'},None)
        with patch.object(e.urllib.request,'urlopen',side_effect=[err,Response(b'{"data":[]}')]) as api,patch.object(e.time,'sleep') as sleep:
            self.assertEqual(e.fetch_page([('limit','1')],1),[])
            self.assertIn(unittest.mock.call(75),sleep.call_args_list)
            self.assertEqual([c.kwargs['timeout'] for c in api.call_args_list],[30,45])
            self.assertEqual(e.NETWORK.summary()['rate_limits'],1)
    def test_recovery_slowly_reduces_level(self):
        n=NetworkController(); n.record('comments','client_timeout',0)
        self.assertEqual(n.timeout,45)
        for _ in range(9):n.record('comments','ok',0)
        self.assertEqual(n.timeout,45)
        n.record('comments','ok',0);self.assertEqual(n.timeout,30)
    def test_old_checkpoint_migration_and_no_duplicate_requests(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(e.time,'sleep'):
            out=Path(tmp); calls=0
            def interrupted(params, delay):
                nonlocal calls
                calls+=1
                if calls==3: raise KeyboardInterrupt
                return candidate_page(params,delay)
            with patch.object(e,'fetch_page',side_effect=interrupted):
                with self.assertRaises(KeyboardInterrupt): e.main(args(out))
            p=out/'checkpoints'/'settings.json'; d=json.loads(p.read_text());d['engine_version']='1.1.2';p.write_text(json.dumps(d))
            with patch.object(e,'fetch_page',side_effect=candidate_page) as api:
                self.assertEqual(e.main(args(out,'--resume')),0);self.assertEqual(api.call_count,4)
    def test_context_cache_and_core_preservation(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(e.time,'sleep'):
            out=Path(tmp)
            post=e.slim_post({'id':'p1','title':'Example title','selftext':'Body','author':'tester','subreddit':'politics','created_utc':1651350000,'score':1})
            self.assertIsNotNone(post)
            with patch.object(e,'fetch_page',side_effect=candidate_page),patch.object(e,'fetch_post_batch',side_effect=e.ApiError('temporary',retryable=True)):
                self.assertEqual(e.main(args(out,'--with-posts')),0)
            core=(out/f'{PERIOD}.txt').read_bytes()
            with patch.object(e,'fetch_page',side_effect=AssertionError('no comment re-query')),patch.object(e,'fetch_post_batch',return_value=[post]) as api:
                self.assertEqual(e.main(args(out,'--with-posts','--resume','--context-only')),0);self.assertEqual(api.call_count,1)
            with patch.object(e,'fetch_page',side_effect=AssertionError('no comment re-query')),patch.object(e,'fetch_post_batch',side_effect=AssertionError('cache miss')):
                self.assertEqual(e.main(args(out,'--with-posts','--resume','--context-only')),0)
            self.assertEqual(core,(out/f'{PERIOD}.txt').read_bytes())
            self.assertTrue(all(d['post_title']=='Example title' for d in load_docs(out)))
            self.assertEqual(json.loads((out/'query.json').read_text())['result']['postContextStatus'],'complete')
            self.assertEqual(json.loads((out/'network_report.json').read_text())['cache_hits'],1)

if __name__=='__main__':unittest.main()
