"""Conservative sequential Arctic Shift network controller (standard library only)."""
from bisect import insort
from collections import Counter, deque
import csv
import json
import math
import sys
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

INTERVALS = (1, 2, 4, 8, 15, 30)
TIMEOUTS = (30, 45, 60, 90, 120, 120)
MAX_AUTOMATIC_NETWORK_WAIT = 24 * 60 * 60
NON_REQUEST_EVENTS = {'cooldown', 'cache_hit', 'pace_wait', 'pending_cooldown'}


def server_wait(headers):
    """Parse relative delays and absolute reset times into seconds to wait."""
    if not headers:
        return 0.0
    h = {str(k).lower(): str(v) for k, v in headers.items()}
    now = time.time()

    def seconds(value, absolute=False):
        try:
            n = float(value)
            if not absolute:
                return n
            # Reset-At can carry a Unix timestamp in seconds or milliseconds.
            if n >= 1_000_000_000_000:
                n /= 1000
            return n - now
        except (TypeError, ValueError):
            try:
                dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
            except (TypeError, ValueError):
                try: dt = parsedate_to_datetime(value)
                except (TypeError, ValueError, OverflowError): return 0
            if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp() - now
    values = [seconds(h.get('retry-after', '')), seconds(h.get('x-ratelimit-reset', '')), seconds(h.get('x-ratelimit-reset-at', ''), True)]
    return max([0.0] + [x for x in values if math.isfinite(x)])


class NetworkController:
    fields = ('utc', 'endpoint', 'outcome', 'seconds', 'timeout', 'interval', 'attempt', 'wait_seconds')
    def __init__(self, out=None, base_delay=1):
        self.out = Path(out) if out else None
        self.base_delay = max(1, base_delay)
        self.level = self.streak = 0
        self.server_history = deque(maxlen=8)
        self.server_streak = 0
        self.server_level = 0
        self.last = None
        self._outcomes = Counter()
        self._success_times = []
        self._requests = self._retries = 0
        self._wait_seconds = self._pacing_seconds = 0.0
        self._request_seconds = self._retry_wait_seconds = self._cooldown_seconds = 0.0
        self._resume_wait_until = 0.0
        if self.out:
            self.out.mkdir(parents=True, exist_ok=True)
            path = self.out / 'network_events.csv'
            if path.exists():
                with path.open(encoding='utf-8', newline='') as f:
                    last_event = None
                    for row in csv.DictReader(f):
                        self._count_event(row['outcome'], float(row['seconds']), int(row['attempt']), float(row['wait_seconds']))
                        self._update_pacing(row['outcome'])
                        last_event = row
                    if last_event:
                        wait = float(last_event['wait_seconds'])
                        # Older versions could log a millisecond timestamp as a delay.
                        if 0 < wait <= MAX_AUTOMATIC_NETWORK_WAIT:
                            self._resume_wait_until = datetime.fromisoformat(last_event['utc']).timestamp() + wait
    @property
    def interval(self): return max(self.base_delay, INTERVALS[self.level], (1, 3, 5, 8, 15, 30)[self.server_level])
    @property
    def timeout(self): return TIMEOUTS[self.level]
    def before(self):
        remaining = self._resume_wait_until - time.time()
        if 0 < remaining <= MAX_AUTOMATIC_NETWORK_WAIT:
            print(f'  NETWORK resuming after remaining cooldown ({remaining:.0f}s)', file=sys.stderr, flush=True)
            time.sleep(remaining)
        self._resume_wait_until = 0.0
        if self.last is not None:
            wait = max(0, self.interval - (time.monotonic() - self.last))
            if wait > 0:
                self.record("pacing", "pace_wait", time.monotonic(), wait=round(wait, 3))
                time.sleep(wait)
        self.last = time.monotonic()
    def record(self, endpoint, outcome, started, attempt=0, wait=0):
        duration = round(max(0, time.monotonic() - started), 3)
        if self.out:
            p = self.out / 'network_events.csv'
            header = not p.exists() or p.stat().st_size == 0
            with p.open('a', encoding='utf-8', newline='') as f:
                writer = csv.DictWriter(f, fieldnames=self.fields)
                if header: writer.writeheader()
                writer.writerow(dict(zip(self.fields, (datetime.now(timezone.utc).isoformat(), endpoint, outcome, duration, self.timeout, self.interval, attempt, wait))))
        self._count_event(outcome, duration, attempt, wait)
        self._update_pacing(outcome)
        # Update even after successful attempts so a pause cannot leave the GUI
        # showing an older request count. CSV remains the authoritative journal.
        if self.out: self.report()

    def _update_pacing(self, outcome):
        # A server-side query timeout is not a socket timeout. Use recent
        # outcomes and consecutive failures, rather than accumulating every 422
        # forever. Explicit service rate limits remain on the conservative path.
        if outcome in ('ok', 'server_timeout'):
            failed = outcome == 'server_timeout'
            self.server_history.append(int(failed))
            self.server_streak = self.server_streak + 1 if failed else 0
            ratio = sum(self.server_history) / len(self.server_history)
            history_level = (0 if ratio == 0 else 1 if ratio <= .25 else 2 if ratio <= .5 else 3 if ratio <= .75 else 4)
            streak_level = (0, 2, 3, 4, 5)[min(self.server_streak, 4)]
            self.server_level = max(history_level, streak_level)
        if outcome == 'ok':
            self.streak += 1
            if self.streak >= 10:
                self.level = max(0,self.level-1); self.streak=0
        elif outcome not in NON_REQUEST_EVENTS and outcome != 'server_timeout':
            self.level = min(5,self.level+1); self.streak=0
        elif outcome == 'server_timeout':
            self.streak = 0

    def _count_event(self, outcome, duration, attempt, wait):
        if outcome == 'pending_cooldown':
            return
        self._outcomes[outcome] += 1
        self._wait_seconds += wait
        if outcome == 'pace_wait':
            self._pacing_seconds += wait
        elif outcome == 'cooldown':
            self._cooldown_seconds += wait
        elif outcome != 'cache_hit':
            self._requests += 1
            self._retries += int(attempt > 0)
            self._request_seconds += duration
            self._retry_wait_seconds += wait
        if outcome == 'ok':
            insort(self._success_times, duration)

    def summary(self):
        times = self._success_times
        count = len(times)
        median = (times[(count - 1) // 2] + times[count // 2]) / 2 if count else None
        return dict(
            requests=self._requests,
            successful=count,
            timeouts=sum(count for outcome, count in self._outcomes.items() if 'timeout' in outcome),
            rate_limits=self._outcomes['http_429'],
            retries=self._retries,
            median_success_seconds=median,
            p95_success_seconds=times[math.ceil(.95 * count) - 1] if count else None,
            cache_hits=self._outcomes['cache_hit'],
            scheduled_wait_seconds=self._wait_seconds,
            pacing_wait_seconds=self._pacing_seconds,
            request_elapsed_seconds=self._request_seconds,
            retry_wait_seconds=self._retry_wait_seconds,
            cooldown_wait_seconds=self._cooldown_seconds,
            server_timeouts=self._outcomes['server_timeout'],
            client_timeouts=self._outcomes['client_timeout'],
            current_interval=self.interval,
            current_timeout=self.timeout,
        )

    def report(self):
        summary = self.summary()
        if self.out:
            temp=self.out/'network_report.tmp'
            temp.write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
            temp.replace(self.out/'network_report.json')
        return summary
