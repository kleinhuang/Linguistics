# ShiftCorpus GUI — Changelog / 更新日志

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
