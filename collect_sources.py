"""Collect one comment page per UTC day, with an optional second archive."""

import argparse
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import csv
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import random
from threading import Event
import time

from benchmark_sources import (
    ARCTIC, ENDPOINTS, PAGE_SIZE, PULLPUSH, PULLPUSH_LAST_DAY, QUOTA, REQUEST_INTERVAL,
    TIMEOUT, Archive, Probe, anchor, audit_row, filter_args, preferred_source,
)
import shift_corpus_engine as engine


POLICIES = (ARCTIC, PULLPUSH, 'arctic-first', 'balanced-fallback')
RETRYABLE_STATUSES = {
    'timeout', 'transport_error', 'invalid_response', 'source_cooldown',
    'http_408', 'http_422', 'http_429', 'http_500', 'http_502', 'http_503', 'http_504',
}


def primary_for(day, policy):
    if policy == 'balanced-fallback':
        return preferred_source(day)
    return ARCTIC if policy == 'arctic-first' else policy


def collect(days, origin, seed, policy, out, budget, resume, page_size, offline=False):
    primary = {day: primary_for(day, policy) for day in days}
    queues = {source: deque([(day, True) for day in days if primary[day] == source]) for source in ENDPOINTS}
    stop = Event()
    archives = {source: Archive(source, filter_args(), page_size, stop) for source in ENDPOINTS}
    results = {day: {} for day in days}
    cached_full_days = set()
    attempted = []
    started = time.monotonic()
    deadline = started + budget if budget else float('inf')

    if resume:
        for source, archive in archives.items():
            # Restore the remaining service-directed wait even if the next day differs.
            for path in (out / 'candidate_pages' / source).glob('*.json'):
                saved = json.loads(path.read_text(encoding='utf-8'))
                if len(saved['probe']['comments']) >= QUOTA:
                    cached_full_days.add(date.fromisoformat(path.stem))
                remaining = saved['cooldown'] - (time.time() - saved['finished_at'])
                if remaining > 0:
                    archive.next_at = max(archive.next_at, time.monotonic() + remaining)

    def fetch(source, day, retry=False):
        path = out / 'candidate_pages' / source / f'{day}.json'
        if not retry and path.is_file():
            cached = json.loads(path.read_text(encoding='utf-8'))
            result = Probe(**cached['probe'])
            if offline or day in cached_full_days or result.status in ('ok', 'empty_or_filtered'):
                return result, False
        if offline:
            return Probe('not_probed'), False
        if max(time.monotonic(), archives[source].next_at) + TIMEOUT > deadline:
            return Probe('budget_expired'), False
        probe = archives[source].fetch(*anchor(day, seed))
        if probe.status in ('source_cooldown', 'cancelled'):
            return probe, False
        engine.atomic_json(path, {'finished_at': time.time(), 'cooldown': probe.cooldown,
                                  'probe': vars(probe)})
        return probe, True

    def run_queue(pool, queues, recovery_sources=None):
        running = {}
        for_retry = recovery_sources is not None
        retry_events = []
        while running or any(queues.values()):
            active = {item[0] for item in running.values()}
            for source, queue in queues.items():
                if queue and source not in active:
                    day, is_primary = queue.popleft()
                    running[pool.submit(fetch, source, day, for_retry)] = (source, day, is_primary)
            done, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                source, day, is_primary = running.pop(future)
                probe, live = future.result()
                if live or not for_retry:
                    results[day][source] = probe
                if live:
                    event = audit_row(day, source, probe)
                    attempted.append(event)
                    if for_retry:
                        retry_events.append(event)
                print(f'{day} {source} {probe.status}: {len(probe.comments)} eligible', flush=True)
                if is_primary and len(probe.comments) < QUOTA:
                    alternate = PULLPUSH if source == ARCTIC else ARCTIC
                    fallback_allowed = policy not in ENDPOINTS and day < PULLPUSH_LAST_DAY
                    if for_retry:
                        fallback_allowed = alternate in recovery_sources[day]
                    if fallback_allowed:
                        queues[alternate].append((day, False))
        return retry_events

    with ThreadPoolExecutor(max_workers=len(archives)) as pool:
        try:
            run_queue(pool, queues)
            selected, first_audit = choose_rows(days, results, origin, seed, policy)
            first_short = {record['date'] for record in first_audit if record['retained'] < QUOTA}
            recovery_sources = {}
            for day, sources in results.items():
                if day.isoformat() in first_short:
                    retryable = {source for source, probe in sources.items() if probe.status in RETRYABLE_STATUSES}
                    if retryable:
                        recovery_sources[day] = retryable
            retry_events = []
            final_audit = first_audit
            if recovery_sources and not offline:
                print(f'AUTO-RETRY: {len(recovery_sources)} days scheduled', flush=True)
                for day, sources in recovery_sources.items():
                    source = primary[day]
                    if source in sources:
                        queues[source].append((day, True))
                    else:
                        only_failed_source = next(iter(sources))
                        queues[only_failed_source].append((day, False))
                retry_events = run_queue(pool, queues, recovery_sources)
                if retry_events:
                    selected, final_audit = choose_rows(days, results, origin, seed, policy)
        finally:
            stop.set()

    retried = {event['date'] for event in retry_events}
    remaining = {record['date'] for record in final_audit if record['retained'] < QUOTA}
    recovered = retried - remaining
    retry_summary = {
        'first_pass_under_quota_days': len(first_short),
        'first_pass_retryable_days': len(recovery_sources),
        'retried_days': len(retried),
        'recovered_days': len(recovered),
        'remaining_under_quota_days': len(remaining),
        'remaining_zero_comment_days': sum(record['retained'] == 0 for record in final_audit),
        'live_requests': len(retry_events),
        'retried_dates': sorted(retried),
        'recovered_dates': sorted(recovered),
        'remaining_under_quota_dates': sorted(remaining),
        'probe_events': retry_events,
    }
    return selected, final_audit, results, attempted, retry_summary, time.monotonic() - started


def choose_rows(days, results, origin, seed, policy):
    selected = []
    day_audit = []
    seen_ids = set()
    window_seen = {}
    for day in days:
        window_start = origin + timedelta(days=90 * ((day - origin).days // 90))
        primary = primary_for(day, policy)
        ordered_sources = sorted(results[day], key=lambda source: (source != primary, source))
        exact, prefix = window_seen.setdefault(window_start, (set(), set()))
        best = []
        providing_source = None
        for source in ordered_sources:
            candidates = results[day][source].comments[:]
            random.Random(f'{seed}:{day}:draw').shuffle(candidates)
            preview_exact, preview_prefix = exact.copy(), prefix.copy()
            sample = []
            for row in candidates:
                fingerprint = engine.text_fingerprint(row['body'])
                if row['id'] in seen_ids or engine.seen_duplicate(*fingerprint, preview_exact, preview_prefix):
                    continue
                engine.remember_duplicate(*fingerprint, preview_exact, preview_prefix)
                sample.append(row)
                if len(sample) == QUOTA:
                    break
            if len(sample) > len(best):
                best = sample
                providing_source = source
            if len(best) == QUOTA:
                break
        for row in best:
            seen_ids.add(row['id'])
            engine.remember_duplicate(*engine.text_fingerprint(row['body']), exact, prefix)
            selected.append((window_start, day, providing_source, row))
        day_audit.append({'date': day.isoformat(), 'primary': primary, 'selected_source': providing_source,
                          'retained': len(best), 'probe_status': {k: v.status for k, v in results[day].items()}})
    return selected, day_audit


def export(out, selected, day_audit, args):
    folders = {}
    filters = filter_args()
    for start, day, source, row in selected:
        stop = min(start + timedelta(days=89), args.before)
        period_id = f'{start}_{stop}'
        folders.setdefault(period_id, []).append((day, source, row))
    by_window = {}
    for period, items in folders.items():
        docs = []
        for day, source, row in sorted(items, key=lambda item: (item[2]['createdUtc'], item[2]['id'])):
            text, quotes = engine.clean_document(row['body'], filters)
            docs.append({'id': row['id'], 'sample_day_utc': day.isoformat(),
                         'timestamp_utc': engine.utc_parts(row['createdUtc'])['iso'],
                         'source': source, 'source_endpoint': ENDPOINTS[source],
                         'word_count': engine.word_count(text), 'permalink': row['permalink'],
                         'cleaned_text': text, 'excluded_quotes': quotes})
        (out / f'{period}.jsonl').write_text(''.join(json.dumps(doc, ensure_ascii=False) + '\n' for doc in docs), encoding='utf-8')
        (out / f'{period}.txt').write_text('\n\n'.join(doc['cleaned_text'] for doc in docs) + '\n', encoding='utf-8-sig')
        index_columns = ('id', 'sample_day_utc', 'timestamp_utc', 'word_count', 'permalink', 'source', 'source_endpoint')
        index_rows = ((doc[column] for column in index_columns) for doc in docs)
        engine.write_index(out / f'{period}.index.txt', index_columns, index_rows)
        with (out / f'{period}.csv').open('w', newline='', encoding='utf-8-sig') as stream:
            writer = csv.DictWriter(stream, fieldnames=docs[0].keys())
            writer.writeheader()
            writer.writerows(docs)
        by_window[period] = dict(Counter(doc['source'] for doc in docs))
    return {'dates_requested': len(day_audit), 'full_days': sum(row['retained'] == QUOTA for row in day_audit),
            'days_with_data': sum(row['retained'] > 0 for row in day_audit), 'comments': len(selected),
            'comments_by_source': dict(Counter(source for _, _, source, _ in selected)),
            'comments_by_window_and_source': by_window, 'days': day_audit}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--after', type=date.fromisoformat, default=date(2022, 5, 1))
    parser.add_argument('--before', type=date.fromisoformat, default=date(2026, 11, 20))
    parser.add_argument('--dates', nargs='+', type=date.fromisoformat)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--policy', choices=POLICIES, default='arctic-first')
    parser.add_argument('--page-size', type=int, default=PAGE_SIZE)
    parser.add_argument('--budget-seconds', type=int, default=0, help='Stop starting requests after this budget. 0 means unlimited.')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--offline', action='store_true', help='Re-export an existing run solely from saved responses.')
    args = parser.parse_args()
    if args.after > args.before or args.budget_seconds < 0 or not 1 <= args.page_size <= 100:
        parser.error('Use a valid date range, nonnegative budget and page size of 1–100.')
    if args.offline and not args.resume:
        parser.error('--offline requires --resume.')
    days = sorted(set(args.dates)) if args.dates else [args.after + timedelta(days=i) for i in range((args.before - args.after).days + 1)]
    if any(day < args.after or day > args.before for day in days):
        parser.error('Every explicit date must be within the overall study range.')
    settings = {'subreddit': 'politics', 'after': args.after.isoformat(), 'before': args.before.isoformat(),
                'dates': [day.isoformat() for day in days], 'seed': args.seed, 'policy': args.policy,
                'page_size': args.page_size, 'quota': QUOTA, 'timeout_seconds': TIMEOUT,
                'min_interval_seconds': REQUEST_INTERVAL, 'fallback_before_utc': PULLPUSH_LAST_DAY.isoformat(),
                'sources': ENDPOINTS}
    path = args.out / 'collection_settings.json'
    with engine.run_lock(args.out):
        if args.resume:
            if json.loads(path.read_text(encoding='utf-8')) != settings:
                parser.error('Resume requires the original collection settings.')
        elif path.exists():
            parser.error('Output already contains a run; use --resume or a new directory.')
        else:
            engine.atomic_json(path, settings)
        selected, audit, results, attempted, retry_summary, elapsed = collect(
            days, args.after, args.seed, args.policy, args.out, args.budget_seconds,
            args.resume, args.page_size, args.offline,
        )
        summary = export(args.out, selected, audit, args)
        summary.update({'live_requests_this_session': len(attempted), 'wall_seconds_this_session': round(elapsed, 3),
                        'response_bytes_this_session': sum(item['response_bytes'] for item in attempted),
                        'probe_events': [audit_row(day, source, sample) for day in days for source, sample in results[day].items()],
                        'automatic_retry': retry_summary})
        engine.atomic_json(args.out / 'collection_report.json', summary)
    if not args.offline:
        print(f"Automatic retry: {retry_summary['retried_days']} days retried, "
              f"{retry_summary['recovered_days']} recovered, "
              f"{retry_summary['remaining_under_quota_days']} still below quota.", flush=True)
    print(f"{summary['comments']} comments from {summary['days_with_data']}/{len(days)} days, {len(attempted)} live requests, {elapsed:.1f}s.", flush=True)


if __name__ == '__main__':
    main()
