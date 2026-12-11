"""Matched, metered probes for two Reddit comment archives."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, time as day_time, timedelta, timezone
import json
from pathlib import Path
import random
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from network_manager import MAX_AUTOMATIC_NETWORK_WAIT, server_wait
import shift_corpus_engine as engine


ARCTIC = 'arctic-shift'
PULLPUSH = 'pullpush'
ENDPOINTS = {ARCTIC: engine.API, PULLPUSH: 'https://api.pullpush.io/reddit/search/comment/'}
PULLPUSH_LAST_DAY = date(2026, 10, 10)
STUDY_START = date(2022, 5, 1)
PROBE_DATES = (
    '2022-05-03', '2023-11-17', '2024-10-07', '2025-05-05',
    '2026-10-09', '2026-10-20', '2026-11-03', '2026-11-20',
)
PAGE_SIZE = 25
REQUEST_INTERVAL = 2.0
TIMEOUT = 12
QUOTA = 3


@dataclass
class Probe:
    status: str
    response_bytes: int = 0
    elapsed: float = 0.0
    cooldown: float = 0.0
    comments: list[dict] = field(default_factory=list)


def anchor(day, seed):
    start = int(datetime.combine(day, day_time(), timezone.utc).timestamp())
    end = start + 86400
    return random.Random(f'{seed}:{day.isoformat()}').randrange(start, end), end


def filter_args():
    return engine.parse_args(['--subreddit', 'politics', '--english', '--exclude-bots',
                              '--exclude-nsfw', '--near-dup', '--min-words', '5'])


def eligible_comments(rows, start, end, filters):
    rows_by_id = {}
    for raw in rows:
        if not isinstance(raw, dict) or str(raw.get('subreddit')).lower() != 'politics':
            continue
        comment = engine.slim(raw)
        if not comment or not start <= comment['createdUtc'] < end:
            continue
        if engine.keep_comment(comment, filters) and engine.clean_document(comment['body'], filters)[0]:
            rows_by_id.setdefault(comment['id'], comment)
    return sorted(rows_by_id.values(), key=lambda row: (row['createdUtc'], row['id']))


class Archive:
    def __init__(self, name, filters, page_size=PAGE_SIZE, stop=None):
        self.name = name
        self.filters = filters
        self.page_size = page_size
        self.stop = stop
        self.next_at = 0.0

    def fetch(self, start, end):
        size_key = 'limit' if self.name == ARCTIC else 'size'
        params = {'subreddit': 'politics', 'after': start - 1, 'before': end,
                  'sort': 'asc', size_key: self.page_size}
        if self.name == PULLPUSH:
            params['sort_type'] = 'created_utc'
        request = Request(ENDPOINTS[self.name] + '?' + urlencode(params),
                          headers={'User-Agent': engine.UA, 'Accept': 'application/json'})
        delay = max(0.0, self.next_at - time.monotonic())
        if delay > MAX_AUTOMATIC_NETWORK_WAIT:
            return Probe('source_cooldown')
        if self.stop is None:
            time.sleep(delay)
        elif self.stop.wait(delay):
            return Probe('cancelled')
        started = time.monotonic()
        result = Probe('transport_error')
        try:
            with urlopen(request, timeout=TIMEOUT) as response:
                payload = response.read()
                result.response_bytes = len(payload)
                if response.headers.get('X-RateLimit-Remaining') == '0':
                    result.cooldown = max(15.0, server_wait(response.headers))
            data = json.loads(payload).get('data')
            result.status = 'invalid_response'
            if isinstance(data, list):
                result.comments = eligible_comments(data, start, end, self.filters)
                result.status = 'ok' if result.comments else 'empty_or_filtered'
        except HTTPError as error:
            result.status = f'http_{error.code}'
            with error:
                try:
                    result.response_bytes = len(error.read(65536))
                except OSError:
                    pass
            if error.code in (422, 429, 503) or (error.headers and error.headers.get('Retry-After')):
                result.cooldown = max(15.0 if error.code == 429 else 5.0, server_wait(error.headers))
        except TimeoutError:
            result.status = 'timeout'
        except (URLError, OSError) as error:
            if isinstance(getattr(error, 'reason', None), TimeoutError):
                result.status = 'timeout'
        except (AttributeError, ValueError):
            result.status = 'invalid_response'
        result.elapsed = time.monotonic() - started
        self.next_at = max(started + REQUEST_INTERVAL, time.monotonic() + result.cooldown)
        return result


def paired_probes(days, seed, budget_seconds, page_size=PAGE_SIZE):
    deadline = time.monotonic() + budget_seconds

    def probe_archive(source):
        archive = Archive(source, filter_args(), page_size)
        results = {}
        started = time.monotonic()
        for day in days:
            if max(time.monotonic(), archive.next_at) + TIMEOUT > deadline:
                break
            result = archive.fetch(*anchor(day, seed))
            results[day] = result
            print(f'{source} {day}: {result.status}, eligible={len(result.comments)}, '
                  f'{result.elapsed:.2f}s, cooldown={result.cooldown:.0f}s', flush=True)
        return results, time.monotonic() - started

    with ThreadPoolExecutor(max_workers=2) as workers:
        pairs = dict(zip(ENDPOINTS, workers.map(probe_archive, ENDPOINTS)))
    return pairs


def preferred_source(day):
    if day >= PULLPUSH_LAST_DAY:
        return ARCTIC
    return ARCTIC if (day - STUDY_START).days % 2 == 0 else PULLPUSH


def audit_row(day, source, sample):
    return {'date': day.isoformat(), 'source': source, 'status': sample.status,
            'eligible_candidates': len(sample.comments), 'response_bytes': sample.response_bytes,
            'request_seconds': round(sample.elapsed, 3), 'cooldown_seconds': round(sample.cooldown, 3)}


def replay(days, probes, policy):
    jobs = []
    deferred = []
    full_days = set()
    retained = {}
    ready = {source: 0.0 for source in ENDPOINTS}
    elapsed = response_bytes = requests = 0
    for day in days:
        if policy in ENDPOINTS:
            jobs.append((day, policy, 0, False))
        elif policy == 'parallel-both':
            jobs.extend((day, source, 0, False) for source in ENDPOINTS)
        else:
            primary = ARCTIC if policy == 'arctic-first' else preferred_source(day)
            jobs.append((day, primary, 0, day < PULLPUSH_LAST_DAY))
    for queue in (jobs, deferred):
        for day, source, available_at, fallback in queue:
            probe = probes[source].get(day)
            if probe is None:
                continue
            start = max(ready[source], available_at)
            done = start + probe.elapsed
            ready[source] = max(start + REQUEST_INTERVAL, done + probe.cooldown)
            elapsed = max(elapsed, done)
            requests += 1
            response_bytes += probe.response_bytes
            size = min(QUOTA, len(probe.comments))
            retained[day] = max(retained.get(day, 0), size)
            if size == QUOTA:
                full_days.add(day)
            elif fallback:
                other = PULLPUSH if source == ARCTIC else ARCTIC
                deferred.append((day, other, done, False))
    return {'policy': policy, 'full_days': len(full_days), 'days_with_data': sum(n > 0 for n in retained.values()),
            'eligible_up_to_quota': sum(retained.values()), 'requests': requests, 'response_bytes': response_bytes,
            'replay_seconds': round(elapsed, 3)}


def overlap(days, probes):
    both_available = shared = union = identical = 0
    for day in days:
        left, right = (probes[source].get(day) for source in ENDPOINTS)
        if not (left and right and left.comments and right.comments):
            continue
        both_available += 1
        a, b = ({row['id']: row['body'] for row in probe.comments} for probe in (left, right))
        common = a.keys() & b.keys()
        shared += len(common)
        union += len(a.keys() | b.keys())
        identical += sum(a[key] == b[key] for key in common)
    return {'both_available_days': both_available, 'shared_ids': shared, 'union_ids': union,
            'shared_ids_with_matching_body': identical}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dates', nargs='+', type=date.fromisoformat,
                        default=[date.fromisoformat(value) for value in PROBE_DATES])
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--page-size', type=int, default=PAGE_SIZE)
    parser.add_argument('--budget-seconds', type=int, default=420)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.page_size <= 100 or args.budget_seconds < TIMEOUT:
        parser.error('Use a page size of 1–100 and a budget at least as long as the timeout.')
    days = sorted(set(args.dates))
    started = datetime.now(timezone.utc).isoformat()
    pairs = paired_probes(days, args.seed, args.budget_seconds, args.page_size)
    probes = {name: item[0] for name, item in pairs.items()}
    policies = [replay(days, probes, policy) for policy in (*ENDPOINTS, 'arctic-first', 'balanced-fallback', 'parallel-both')]
    result = {'started_at_utc': started, 'seed': args.seed, 'dates': [day.isoformat() for day in days],
              'sample_page_size': args.page_size, 'timeout_seconds': TIMEOUT, 'min_interval_seconds': REQUEST_INTERVAL,
              'per_source_wall_seconds': {name: round(item[1], 3) for name, item in pairs.items()},
              'probes': [audit_row(day, source, sample) for source in ENDPOINTS for day, sample in probes[source].items()],
              'eligible_comment_overlap': overlap(days, probes), 'policies': policies}
    engine.atomic_json(args.out, result)
    print(json.dumps(policies, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
