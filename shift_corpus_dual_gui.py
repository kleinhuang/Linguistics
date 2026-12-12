#!/usr/bin/env python3
"""The original ShiftCorpus desktop interface for the dual-source command line."""

from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import signal
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from benchmark_sources import Archive, ENDPOINTS, PAGE_SIZE, QUOTA, anchor, filter_args
from collect_sources import POLICIES
from shift_corpus_gui import (
    App, BG, ROOT, WHITE, build_window_options, check_dates, command_preview,
    create_run_directory, estimate_windows, run_folder_name, ui_font,
)


VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
ENGINE = ROOT / 'collect_sources.py'
WINDOW_DAYS = 90
WINDOW_QUOTA = WINDOW_DAYS * QUOTA
DAY_RESULT = re.compile(r'^(\d{4}-\d{2}-\d{2}) (arctic-shift|pullpush) \S+: \d+ eligible$')
RETRY_STARTED = re.compile(r'^AUTO-RETRY: (\d+) days scheduled$')

TEXT = {
    'zh': {
        'window_title': f'ShiftCorpus GUI v{VERSION} · 双源语料采集',
        'subtitle': 'Arctic Shift 与 PullPush · Reddit 评论采集',
        'filters': '来源与输出',
        'policy': '来源策略',
        'page_size': '每页候选数',
        'budget': '请求时间预算（秒，0 为不限）',
        'source_help': '默认优先 Arctic Shift，符合条件的缺额日期由 PullPush 补抓。',
        'output_hint': '结果保存在独立子文件夹，包含语料、来源索引和采集报告。',
        'offline': '离线重导出',
        'progress_days': '已收到 {done}/{total} 天的查询结果',
        'coverage': '导出 {comments}/{target} 条评论 · {full}/{days} 天达标',
        'retry_progress': '正在自动补跑 {days} 个日期',
        'retry_result': '自动补跑 {retried_days} 天 · {recovered_days} 天达标',
        'report_title': '采集结果',
        'report_details': (
            '首轮未达标：{first_pass_under_quota_days} 天\n'
            '其中符合自动补跑条件：{first_pass_retryable_days} 天\n'
            '实际自动补跑：{retried_days} 天（{live_requests} 次请求）\n'
            '补跑后达标：{recovered_days} 天\n'
            '最终仍未达标：{remaining_under_quota_days} 天'
            '（其中 {remaining_zero_comment_days} 天没有评论）'
        ),
        'completed_with_gaps': '已完成 · 有缺额',
        'api_testing': '正在测试 Arctic Shift 和 PullPush…',
        'not_dual_run': '请选择包含 collection_settings.json 的双源任务文件夹。',
        'stop_requested': '正在暂停。已保存的候选页会用于恢复。',
    },
    'en': {
        'window_title': f'ShiftCorpus GUI v{VERSION} · Dual-source collector',
        'subtitle': 'Arctic Shift and PullPush · Reddit comment collection',
        'filters': 'Sources & output',
        'policy': 'Source policy',
        'page_size': 'Candidates per page',
        'budget': 'Request budget (seconds, 0 for unlimited)',
        'source_help': 'Arctic Shift is the default primary, with PullPush fallback for eligible gaps.',
        'output_hint': 'Each run saves its corpus, source indexes, and report in a separate folder.',
        'offline': 'Re-export offline',
        'progress_days': 'Query results received for {done}/{total} days',
        'coverage': 'Exported {comments}/{target} comments · {full}/{days} days at quota',
        'retry_progress': 'Automatically retrying up to {days} dates',
        'retry_result': 'Retried {retried_days} days · {recovered_days} reached quota',
        'report_title': 'Collection results',
        'report_details': (
            'Days below quota after the first pass: {first_pass_under_quota_days}\n'
            'Of those, days with retryable requests: {first_pass_retryable_days}\n'
            'Days actually retried: {retried_days} ({live_requests} requests)\n'
            'Days that reached quota after retry: {recovered_days}\n'
            'Days still below quota: {remaining_under_quota_days}'
            ' ({remaining_zero_comment_days} with zero comments)'
        ),
        'completed_with_gaps': 'Complete with gaps',
        'api_testing': 'Checking Arctic Shift and PullPush…',
        'not_dual_run': 'Choose a dual-source run folder containing collection_settings.json.',
        'stop_requested': 'Pausing. Saved candidate pages will be reused on resume.',
    },
}


def window_options(values):
    return build_window_options(values['after'], values['before'], WINDOW_DAYS, WINDOW_QUOTA, 'proportional')


def make_dual_command(values, *, dates=None, resume=False, offline=False):
    after, before = check_dates(values['after'], values['before'])
    seed = int(values['seed'])
    page_size = int(values['page_size'])
    budget = int(values['budget_seconds'])
    policy = values['policy']
    output = values['out'].strip()
    if not output or policy not in POLICIES or not 1 <= page_size <= 100 or budget < 0:
        raise ValueError('请选择输出目录和有效参数 / Use an output folder, page size 1–100 and a nonnegative budget.')
    if dates is None and values.get('only_period'):
        selected = next((option for option in window_options(values) if option['id'] == values['only_period']), None)
        if selected is None:
            raise ValueError('所选窗口不属于当前日期范围 / The selected window is outside the date range.')
        start = date.fromisoformat(selected['start'])
        dates = [(start + timedelta(days=i)).isoformat() for i in range(selected['days'])]
    if dates is not None and (not dates or any(not after <= date.fromisoformat(day) <= before for day in dates)):
        raise ValueError('任务日期不属于当前日期范围 / Run dates are outside the date range.')
    command = [sys.executable, '-u', str(ENGINE), '--after', after.isoformat(), '--before', before.isoformat(),
               '--seed', str(seed), '--policy', policy, '--page-size', str(page_size),
               '--budget-seconds', str(budget), '--out', str(Path(output).expanduser())]
    if dates:
        command.extend(['--dates', *dates])
    if resume:
        command.append('--resume')
    if offline:
        command.append('--offline')
    return command, len(dates) if dates else (before - after).days + 1


class DualApp(App):
    version = VERSION

    def t(self, key, **kwargs):
        label = TEXT[self.language.get()].get(key)
        return label.format(**kwargs) if label is not None else super().t(key, **kwargs)

    def _variables(self):
        super()._variables()
        self.vars['period_days'].set(str(WINDOW_DAYS))
        self.vars['sample_per_period'].set(str(WINDOW_QUOTA))
        self.vars['policy'] = tk.StringVar(value='arctic-first')
        self.vars['page_size'] = tk.StringVar(value=str(PAGE_SIZE))
        self.vars['budget_seconds'] = tk.StringVar(value='0')
        self.observed_days = set()
        self.target_days = 0
        self.active_range = ''
        self.retry_scheduled = None
        self.offline_run = False

    def _layout(self):
        super()._layout()
        self.context_button.configure(text=self.t('offline'), command=lambda: self._resume(offline=True))
        self.outer.configure(padding=(24, 14, 24, 12))
        self.command_text.configure(height=2, pady=5)
        self.logs.configure(height=6, pady=6)
        self.outer.pack_forget()
        if not hasattr(self, 'viewport'):
            self.viewport = tk.Canvas(self, background=BG, highlightthickness=0)
            self.viewport.pack(side='left', fill='both', expand=True)
            self.viewport_scroll = ttk.Scrollbar(self, orient='vertical', command=self.viewport.yview)
            self.viewport.configure(yscrollcommand=self.viewport_scroll.set)
            self.viewport.bind('<Configure>', self._fit_layout)
        if hasattr(self, 'viewport_item'):
            self.viewport.delete(self.viewport_item)
        self.viewport_item = self.viewport.create_window(0, 0, anchor='nw', window=self.outer)
        self.outer.tkraise(self.viewport)
        self.viewport_scroll.tkraise(self.outer)
        self.outer.bind('<Configure>', self._fit_layout)

    def _fit_layout(self, _event=None):
        width, height = self.viewport.winfo_width(), self.viewport.winfo_height()
        content_height = self.outer.winfo_reqheight()
        self.viewport.itemconfigure(self.viewport_item, width=width, height=max(height, content_height))
        self.viewport.configure(scrollregion=(0, 0, width, max(height, content_height)))
        if content_height > height and not self.viewport_scroll.winfo_manager():
            self.viewport_scroll.pack(side='right', fill='y', before=self.viewport)
        elif content_height <= height and self.viewport_scroll.winfo_manager():
            self.viewport_scroll.pack_forget()

    def _set_language(self, event=None):
        super()._set_language(event)
        if self.status_key == 'completed_with_gaps':
            self._status(self.status_key)
        if self.proc is not None:
            self.test_button.configure(state='disabled')
        if self.active_range:
            self.current_window.set(self.t('current_window', window=self.active_range))
        if self.observed_days:
            self._display_progress()
        if self.status_key in ('completed', 'completed_with_gaps'):
            self._show_report()

    def _left(self, frame):
        ttk.Label(frame, text=self.t('range'), style='White.TLabel', font=(ui_font(), 12, 'bold')).pack(anchor='w', padx=16, pady=(14, 6))
        inner = tk.Frame(frame, bg=WHITE)
        inner.pack(fill='x', padx=16)
        for column in (0, 1):
            inner.grid_columnconfigure(column, weight=1)
        fields = (('subreddit', 0, 0), ('seed', 0, 1), ('after', 1, 0), ('before', 1, 1),
                  ('period_days', 2, 0), ('sample_per_period', 2, 1))
        for key, row, column in fields:
            if key in {'subreddit', 'period_days', 'sample_per_period'}:
                box = tk.Frame(inner, bg=WHITE)
                box.grid(row=row, column=column, sticky='ew', padx=(0, 12), pady=6)
                ttk.Label(box, text=self.t(key), style='WhiteMuted.TLabel').pack(anchor='w', pady=(0, 4))
                ttk.Entry(box, textvariable=self.vars[key], width=18, state='readonly').pack(fill='x')
            else:
                self._field(inner, self.t(key), key, row, column)
        picker = tk.Frame(frame, bg=WHITE)
        picker.pack(fill='x', padx=16, pady=(3, 14))
        ttk.Label(picker, text=self.t('only_period'), style='WhiteMuted.TLabel').pack(anchor='w', pady=(0, 4))
        self.window_combo = ttk.Combobox(picker, textvariable=self.window_choice, state='readonly')
        self.window_combo.pack(fill='x')
        self.window_combo.bind('<<ComboboxSelected>>', self._on_window_selected)
        ttk.Label(picker, text=self.t('only_hint'), style='WhiteMuted.TLabel').pack(anchor='w', pady=(4, 0))

    def _right(self, frame):
        ttk.Label(frame, text=self.t('filters'), style='White.TLabel', font=(ui_font(), 12, 'bold')).pack(anchor='w', padx=16, pady=(14, 6))
        options = tk.Frame(frame, bg=WHITE)
        options.pack(fill='x', padx=16)
        for column in (0, 1):
            options.grid_columnconfigure(column, weight=1)
        policy = tk.Frame(options, bg=WHITE)
        policy.grid(row=0, column=0, sticky='ew', padx=(0, 12), pady=6)
        ttk.Label(policy, text=self.t('policy'), style='WhiteMuted.TLabel').pack(anchor='w', pady=(0, 4))
        ttk.Combobox(policy, textvariable=self.vars['policy'], values=POLICIES, width=18, state='readonly').pack(fill='x')
        self._field(options, self.t('page_size'), 'page_size', 0, 1, width=10)
        ttk.Label(frame, text=self.t('source_help'), style='WhiteMuted.TLabel', wraplength=345).pack(anchor='w', padx=16, pady=(5, 0))
        ttk.Label(frame, text=self.t('budget'), style='WhiteMuted.TLabel').pack(anchor='w', padx=16, pady=(10, 4))
        ttk.Entry(frame, textvariable=self.vars['budget_seconds'], width=10).pack(anchor='w', padx=16)
        ttk.Label(frame, text=self.t('output_folder'), style='WhiteMuted.TLabel').pack(anchor='w', padx=16, pady=(10, 4))
        path = tk.Frame(frame, bg=WHITE)
        path.pack(fill='x', padx=16)
        ttk.Entry(path, textvariable=self.vars['out']).pack(side='left', fill='x', expand=True)
        ttk.Button(path, text=self.t('browse'), command=self._browse).pack(side='left', padx=(7, 0))
        ttk.Label(frame, text=self.t('output_hint'), style='WhiteMuted.TLabel', wraplength=345).pack(anchor='w', padx=16, pady=(6, 10))

    def _update_preview(self):
        values = self._values()
        try:
            command, days = make_dual_command(values)
            preview = Path(values['out']).expanduser() / run_folder_name(values, datetime.now())
            command[command.index('--out') + 1] = str(preview)
            windows = 1 if values['only_period'] else estimate_windows(values['after'], values['before'], WINDOW_DAYS, WINDOW_QUOTA, 'proportional')[0]
            summary = self.t('estimated', windows=windows, days=days, target=days * QUOTA)
            text = command_preview(command)
        except (ValueError, OverflowError) as exc:
            text = self.t('invalid_params', error=self.error(exc))
            summary = self.t('check_params')
        self.command_text.configure(state='normal')
        self.command_text.delete('1.0', 'end')
        self.command_text.insert('1.0', text)
        self.command_text.configure(state='disabled')
        self.summary.set(summary)

    def _start(self):
        if self.proc is not None or self.test_busy:
            return
        values = self._values()
        try:
            command, days = make_dual_command(values)
        except (ValueError, OverflowError) as exc:
            messagebox.showerror(self.t('bad_params'), self.error(exc))
            return
        if not ENGINE.is_file():
            messagebox.showerror(self.t('missing_engine'), self.t('missing_engine_msg', engine=ENGINE))
            return
        now = datetime.now().astimezone()
        try:
            dest = create_run_directory(Path(values['out']).expanduser().resolve(), values, now)
            command[command.index('--out') + 1] = str(dest)
            self._launch_dual_run(command, dest, values, now, days)
        except OSError as exc:
            messagebox.showerror(self.t('cannot_create'), str(exc))

    def _resume(self, offline=False):
        if self.proc is not None or self.test_busy:
            return
        initial = self.last_run_dir or Path(self.vars['out'].get()).expanduser()
        choice = filedialog.askdirectory(initialdir=str(initial), title=self.t('resume_choose'))
        if not choice:
            return
        dest = Path(choice).resolve()
        settings_path = dest / 'collection_settings.json'
        if not settings_path.is_file():
            messagebox.showerror(self.t('resume_error'), self.t('not_dual_run'))
            return
        try:
            settings = json.loads(settings_path.read_text(encoding='utf-8'))
            values = {**self._values(), 'out': str(dest), 'only_period': ''}
            for key in ('after', 'before', 'seed', 'policy', 'page_size'):
                values[key] = str(settings[key])
            dates = settings['dates']
            command, days = make_dual_command(values, dates=dates, resume=True, offline=offline)
            from shift_corpus_engine import run_lock
            with run_lock(dest):
                pass
            self.vars['only_period'].set('')
            for key in ('after', 'before', 'seed', 'policy', 'page_size'):
                self.vars[key].set(values[key])
            self.vars['out'].set(str(dest.parent))
            self._log(self.t('resume_msg', path=dest), 'good')
            self._launch_dual_run(command, dest, values, datetime.now().astimezone(), days, resume=True,
                                  scope=f'{min(dates)} — {max(dates)}')
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            messagebox.showerror(self.t('resume_error'), str(exc))

    def _launch_dual_run(self, command, dest, values, now, days, resume=False, scope=None):
        manifest_path = dest / 'run_manifest.json'
        manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if resume and manifest_path.is_file() else {
            'app': 'ShiftCorpus Dual GUI', 'started_at': now.isoformat(), 'run_folder': dest.name,
        }
        manifest.update(version=self.version, settings=values, command=command)
        self.target_days = days
        self.observed_days.clear()
        self.retry_scheduled = None
        self.offline_run = '--offline' in command
        self.active_range = scope or (values['only_period'] or f"{values['after']} — {values['before']}").replace('_', ' — ')
        self.current_window.set(self.t('current_window', window=self.active_range))
        self.network_label.set('—')
        self._display_progress()
        super()._launch_run(command, dest, manifest, now, resume)
        if self.proc is not None:
            self.test_button.configure(state='disabled')

    def _parse_progress(self, line):
        retry_started = RETRY_STARTED.fullmatch(line)
        if retry_started:
            self.retry_scheduled = int(retry_started[1])
            self._display_progress()
            return
        match = DAY_RESULT.match(line)
        if match:
            self.observed_days.add(match[1])
            self._display_progress()

    def _display_progress(self):
        if self.retry_scheduled is None:
            self.progress_label.set(self.t('progress_days', done=len(self.observed_days), total=self.target_days))
        else:
            self.progress_label.set(self.t('retry_progress', days=self.retry_scheduled))
        if self.target_days and self.status_key not in ('completed', 'completed_with_gaps'):
            self.progress.configure(value=min(99.5, 100 * len(self.observed_days) / self.target_days))

    def _show_report(self, notify=False):
        try:
            report = json.loads((self.last_run_dir / 'collection_report.json').read_text(encoding='utf-8'))
            days = report['dates_requested']
            coverage = self.t('coverage', comments=report['comments'], target=days * QUOTA,
                              full=report['full_days'], days=days)
            self.network_label.set(coverage)
            if report['full_days'] < days:
                self._status('completed_with_gaps')
            retry = report.get('automatic_retry')
            if retry is not None and not self.offline_run:
                self.progress_label.set(self.t('retry_result', **retry))
                if notify:
                    messagebox.showinfo(self.t('report_title'), f"{coverage}\n\n{self.t('report_details', **retry)}",
                                        parent=self)
        except (OSError, ValueError, KeyError):
            pass

    def _poll(self):
        active = self.proc is not None
        super()._poll()
        if active and self.proc is None:
            self.test_button.configure(state='normal')
            if self.status_key == 'completed':
                self._show_report(notify=True)

    def _stop(self):
        if os.name == 'nt':
            return super()._stop()
        if self.proc and self.proc.poll() is None:
            self.stopping = True
            self._status('stopping')
            self._log(self.t('stop_requested'), 'warn')
            self.stop_button.configure(state='disabled')
            try:
                self.proc.send_signal(signal.SIGINT)
            except ProcessLookupError:
                pass

    def _test_api(self):
        if self.proc is None:
            super()._test_api()

    def _run_api_test(self, lang='zh'):
        statuses = [(source, Archive(source, filter_args(), page_size=1).fetch(*anchor(date(2022, 5, 1), 1)).status)
                    for source in ENDPOINTS]
        reachable = {'ok', 'empty_or_filtered'}
        success = '已连接' if lang == 'zh' else 'reachable'
        message = ' · '.join(f'{source}: {success if status in reachable else status}' for source, status in statuses)
        self.queue.put(('api', (all(status in reachable for _, status in statuses), message)))


if __name__ == '__main__':
    try:
        DualApp().mainloop()
    except tk.TclError as error:
        print(f'无法启动图形界面 / Could not start the graphical interface: {error}', file=sys.stderr)
        raise SystemExit(1)
