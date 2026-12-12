# ShiftCorpus GUI — Changelog / 更新日志

## v1.2.1 — 双源自动补跑 / Dual-source automatic retry

- 首轮结束后，针对仍缺评论而且遇到可重试错误的日期自动补跑一轮。复用原来的查询参数，遵守各来源的冷却和本次运行预算。
- 任务结束时弹窗显示首轮缺额、实际补跑、恢复达标和剩余缺额的天数。`collection_report.json` 保存补跑请求和日期明细。
- After the first pass, retries transient source failures once for dates below the daily quota, using the same query settings, source cooldowns, and run budget.
- The completion dialog reports days below quota, retried days, recovered days, and remaining gaps. The collection report records retry requests and dates.

## v1.2.0 — Dual-source desktop collector / 双源图形界面

ShiftCorpus GUI v1.2.0 brings dual-source Reddit comment collection to the bilingual desktop interface.

- Uses Arctic Shift first and queries PullPush for eligible coverage gaps.
- Samples within 90-day UTC windows, with up to 3 comments per day and a target of 270 per full window.
- Supports window selection, progress logs, pause, resume, and offline re-export from saved candidates.
- Exports the source archive and API endpoint for each comment, along with a report of the actual coverage.

### 中文

v1.2.0 为 ShiftCorpus 中英文桌面界面加入双源采集。每个完整的 90 天窗口目标 270 条评论。界面支持窗口选择、实时日志、暂停、恢复和离线重导出。每条评论的来源档案和 API 可在索引中查到。


## v1.1.2 — Reliable collection and resumable runs / 可靠性与断点续采补丁

### English
- Preserve executable Unix permissions (0755) on macOS and Linux launchers in release ZIPs; document `bash` and `chmod +x` fallback.
- Retry API timeout payloads, transport failures, temporary HTTP errors and rate limits; respect Retry-After. After request retries are exhausted, restart only the unfinished day after 60/120/240-second cooldowns. Persistent or permanent errors keep the run resumable.
- Atomically save every completed daily sample with settings and counts; reconstruct the original within-window ID/text deduplication state on resume.
- Add bilingual Pause and Resume run controls, restoring original settings and the same output directory across app restarts. Cache completed window context, and guard against concurrent runs or changed parameters.
- Export final corpora only after collection and optional parent-context retrieval succeed; mark completion explicitly. Do not treat intermediate checkpoints as final research data.
- Keep the v1.1.1 seed, day quota, filters, selection algorithm and final corpus formats. Add offline interruption/recovery and GUI pause/resume tests.

### 中文
- 修正正式 ZIP 的 macOS/Linux 启动器权限（0755），补充 `bash`、`chmod +x` 备用启动说明。
- 查询超时、断线、临时 HTTP 故障和限流自动重试，遵守服务端 Retry-After；请求重试耗尽后按60/120/240秒冷却重试未完成日期，持续或永久错误保留可恢复任务。
- 每完成一天原子写入检查点及数量；恢复时重建窗口内评论 ID 与文本去重状态。
- 新增中英双语暂停、恢复任务功能，可跨软件重启恢复原参数、原目录及已完成窗口上下文；防止同一任务并发与参数变更。
- 采集及可选帖子上下文成功后才导出最终语料，并写入完成标记；中间检查点不得当成最终研究数据。
- 保持 v1.1.1 的随机种子、每日配额、过滤规则、选样算法和最终格式；增加离线断线恢复与 GUI 暂停恢复测试。

## v1.1.1 — Bilingual output README / 输出说明双语化
- Generate `README.txt` in each new output with English first, Chinese second.
- Include collection parameters, file descriptions, export counts and warnings in both sections.
- Preserve sampling, API behavior and output format.

## v1.1.0 — Run folder archiving / 每次采集独立归档
- Create a unique, descriptive run folder under the selected output root on each Start.
- Use subreddit, effective date span, all/single selection, and start timestamp in folder names.
- Save `run_manifest.json` with parameters, app version, command, timestamps, and final status.
- Save the engine's complete streamed output to `collection.log`.
- Open Output now opens the latest run directory; past runs are not overwritten.
- Preserve all existing collection filters, window picker, bilingual UI, TLS validation, and retries.

## v1.0.0 — Baseline / 基准版本
- Cross-platform Tkinter GUI; Chinese/English switching; auto-generated window selector.
- Arctic Shift API connectivity diagnostics, SSL setup, and transient connection retries.
