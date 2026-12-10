# ShiftCorpus GUI v1.1.2 — Resumable Collection / 断点续采版

**适用系统 / Supported:** macOS, Windows 10/11, Linux desktops (GNOME, KDE, etc.). **Python 3.10+** and **Tkinter** required. This is a portable **Python source app**, **not** a signed `.app`, `.exe`, or Linux binary. Internet access is needed for Arctic Shift collection.

**中文：** 同一份程序可在 macOS、Windows 和 Linux 上运行，支持右上角即时切换中文 / English。抽样和清洗规则保持不变；新版增加每日检查点与自动恢复。  
**English:** The same project works across macOS, Windows and Linux. Switch Chinese / English at the upper right. Sampling and filtering rules are unchanged; this version adds daily checkpoints and automatic recovery.

## v1.1.2 quick start — pause, resume and automatic recovery

1. Fully extract the ZIP into a writable local folder. Double-click the launcher for your OS. On macOS, if Finder denies execute permission, open Terminal, type `bash ` (with a trailing space), drag `Launch_macOS.command` into the Terminal window, then press Return. To restore double-click launching, use `chmod +x ` followed by the same dragged path. Linux: `chmod +x Launch_Linux.sh`. Python 3.10+ with Tkinter is required.
2. Set your collection parameters and click **Start collection**. Every new Start creates a separate run folder.
3. Each completed UTC day, including a day with zero eligible comments, is committed atomically under `checkpoints/<window>/<YYYY-MM-DD>.json`. Temporary API failures retry the same request up to five times; if exhausted, the unfinished day is retried automatically after 60, 120 and 240 seconds (or longer if the service requests it). Permanent failures and exhausted recovery cycles leave a resumable incomplete run rather than skipping dates. TLS verification stays enabled.
4. Click **Pause** at any time. Only the unfinished day may need to be collected again. You may exit the GUI or shut down the computer after the process has stopped. Do not delete or edit the run folder.
5. Click **Resume run**, select the existing timestamped run folder (not the output root), and the app restores its original settings, seed and window selection. It skips completed days and rebuilds within-window duplicate detection from the saved samples. If post-context retrieval fails, saved comment days are not fetched again. Completed context windows are cached too.
6. Use final TXT, CSV, JSONL and index files for analysis only when `checkpoints/completed.json` exists. Daily checkpoint JSON contains raw intermediate data, including comment metadata; do not import it as an AntConc corpus or publish it inadvertently. A completed day can still be short of its target quota; inspect the final counts and log.

**Limits:** Checkpoints are available for stratified collection (the GUI's normal mode) started with v1.1.2. Older v1.1.1 runs do not have these checkpoints and cannot be resumed automatically. Computer sleep stops active networking until it wakes; this app does not keep the computer awake or run after shutdown. Archive changes can affect results for unfinished days. Do not launch the same run simultaneously in multiple app instances. The seed, quota allocation, filtering and selection rules are unchanged from v1.1.1.

### v1.1.2 快速使用 — 暂停、恢复与自动重试

1. 将 ZIP 完整解压到本地可写目录。双击对应系统的启动器。macOS 若提示无执行权限：打开终端，输入 `bash `（末尾空格），将 `Launch_macOS.command` 拖入终端并回车；若需恢复双击启动，在终端输入 `chmod +x ` 后拖入同一文件并回车。Linux 可执行 `chmod +x Launch_Linux.sh`。需要 Python 3.10+ 和 Tkinter。
2. 设置采集参数后点击 **开始采集**。每次新建任务均创建独立输出文件夹。
3. 每完成一个 UTC 日期（包括无合格评论的日期），立即原子写入 `checkpoints/<窗口>/<YYYY-MM-DD>.json`。暂时性 API 故障先对同一请求最多尝试5次；仍失败则等待60、120、240秒后自动重新采集未完成的当天（如服务端要求更长等待则遵守）。永久性错误或重试耗尽后保留任务以供恢复，不跳过失败日期，不关闭 TLS 验证。
4. 随时点击 **暂停**。已完成日期不会丢失，未完成的当天恢复时可能需要重抓。采集进程停止后可关闭软件甚至关机；请勿删除或修改任务目录。
5. 点击 **恢复任务**，选择之前带时间戳的任务文件夹（不是输出根目录），自动恢复原始参数、随机种子和窗口。跳过已完成日期，并用保存样本重建窗口内去重状态。帖子上下文抓取失败时不会重抓已保存评论；已完成的窗口上下文也会缓存。
6. 只有 `checkpoints/completed.json` 存在时才将最终 TXT、CSV、JSONL、索引文件用于分析。每日检查点是原始中间数据，含评论元数据，不要导入 AntConc 或误公开。已完成日期也可能未达到目标配额，请检查最终计数和日志。

**限制：** 断点续采适用于 v1.1.2 开始的按天分层采样任务（GUI 默认模式）；v1.1.1 旧任务没有检查点，不能自动恢复。电脑休眠时不会继续联网抓取，唤醒后才能继续；关机后软件不在后台运行。API 档案变化仍可能影响未完成日期的样本。不要在多个软件实例中同时打开同一任务。随机种子、配额、清洗和选样规则保持 v1.1.1 的逻辑。

## 1. 安装 / Requirements

| 平台 / Platform | 安装 / Install | 启动 / Start |
|---|---|---|
| macOS | Install Python 3.10+ from [python.org](https://www.python.org/downloads/) with Tcl/Tk | `python3 shift_corpus_gui.py` or `Launch_macOS.command` |
| Windows | Install Python 3.10+ from [python.org](https://www.python.org/downloads/windows/); include Tcl/Tk | `py -3 shift_corpus_gui.py` or double-click `Launch_Windows.bat` |
| Linux (Debian/Ubuntu) | `sudo apt install python3 python3-tk` | `python3 shift_corpus_gui.py` or `./Launch_Linux.sh` |
| Linux (Fedora) | `sudo dnf install python3 python3-tkinter` | `python3 shift_corpus_gui.py` |

**中文：** 完整解压 ZIP，保持 `shift_corpus_gui.py` 与 `shift_corpus_engine.py` 在同一目录。不要直接在 ZIP 预览中运行。macOS 如提示安全限制，可从终端运行 `.command` 或直接使用上表的 `python3` 命令；不要关闭系统安全机制。Linux 需要图形桌面及有效的 `DISPLAY`/Wayland 会话。

**English:** Fully extract the ZIP and keep the GUI and engine files together. Do not launch files from within an archive preview. If macOS restricts the launcher, use Terminal and the Python command above. On Linux, launch in a GUI desktop session (not a headless server).

**Check Tkinter / 检查图形组件:**
```bash
python3 -m tkinter
```
On Windows, use `py -3 -m tkinter` instead.

## 2. 启动器 / Launchers

- `Launch_macOS.command`: macOS desktop launcher; run `bash Launch_macOS.command` from the extracted folder or restore execute permissions with `chmod +x Launch_macOS.command`.
- `Launch_Windows.bat`: Windows launcher; picks `py -3` first, then `python`.
- `Launch_Linux.sh`: Linux desktop launcher; run `bash Launch_Linux.sh`, or `chmod +x Launch_Linux.sh && ./Launch_Linux.sh`.

**中文：** 启动器不会自动安装Python，不会申请管理员权限，也不会改变采集参数。  
**English:** Launchers do not install Python, require administrator privileges, or change research parameters.

## 3. 功能与研究预设 / Features & defaults

| 参数 / Setting | 默认值 / Default |
|---|---|
| Subreddit | `politics` |
| Start / 开始日期 | `2022-05-01` inclusive |
| End / 结束日期 | `2026-11-20` inclusive |
| Window / 时间窗口 | `180` days |
| Sample / 每完整窗口 | `180` comments |
| Seed / 随机种子 | `1` |
| Partial window / 不足窗口 | `proportional` |
| Filters / 过滤 | English, bots, NSFW, near-duplicates (checked) |
| Parent post context / 标题上下文 | On; titles excluded from main frequency corpus |

**中文：** 先点击“测试 API 连接”，成功后先用“仅采集指定窗口”运行 `2022-05-01_2022-10-27`。日志实时显示API异常、窗口和每日采集情况。语言切换不会清除设置与日志。  
**English:** Click **Test API connection** before collecting, then try a pilot using `2022-05-01_2022-10-27` in the optional single-window field. Logs show API errors and window/day sampling. Switching languages preserves settings and logs.

**输出根目录 / Output root:** `~/Documents/ShiftCorpus_Output` if Documents exists; otherwise `~/ShiftCorpus_Output`. You can choose another root in the GUI. **每次新建任务会创建全新子文件夹；恢复任务使用原文件夹。 / Each new Start creates a unique run folder; Resume reuses the original folder.**

**目录命名 / Naming:** `{subreddit}_{startYYYYMMDD}-{endYYYYMMDD}_{all|single}_{runYYYYMMDD-HHMMSS}`. The date range shows the **selected window** when collecting one window, and the full configured range for all windows. Example:

```text
ShiftCorpus_Output/
  politics_20220501-20261120_all_20261122-193000/
    run_manifest.json     # collection parameters, app version, status/exit code
    collection.log        # full streamed engine output / 完整采集日志
    checkpoints/
      settings.json       # immutable collection parameters
      2022-05-01_2022-10-27/
        2022-05-01.json   # completed daily sample
        completed_window.json # cached completed window/context
      completed.json      # created only after successful final export
    query.json            # generated on successful engine export
    README.txt
    2022-05-01_2022-10-27.txt
    2022-05-01_2022-10-27.index.txt
    2022-05-01_2022-10-27.csv
    2022-05-01_2022-10-27.jsonl
```

**中文：** 仅采集某个窗口时，文件夹名中的范围会自动改为所选窗口的日期。同一秒内重复启动会添加 `_01` 等后缀。点击“打开本次输出文件夹”可直接查看最近一次运行结果，若尚未采集则打开根目录。运行中发生错误或暂停时，`run_manifest.json`、`collection.log` 和已完成的每日检查点仍会保留，但最终语料可能尚未写出；不要把不完整运行当作已完成数据。复制命令功能显示基于当前时间生成的示例输出路径，正式运行时会创建自己的唯一文件夹。

**English:** Single-window runs use the selected window in the folder name. Colliding timestamps receive suffixes (`_01`, etc.). Open Latest Run Folder opens the latest run, or the root before the first run. On interruption, the manifest, log and completed daily checkpoints remain, but the final corpus export may not exist yet. The command preview shows a prospective timestamped path; clicking Start creates a unique folder for that actual run.

## 4. 网络与错误 / Networking & troubleshooting

**中文：** 对于 `CERTIFICATE_VERIFY_FAILED`，请修复Python的证书配置；macOS的官方Python安装通常提供 `Install Certificates.command`。`HTTP 403` 不等于没有网络连接，先使用GUI测试按钮观察详细报错。Windows/Linux如缺少Tkinter，按上表安装相应组件。  
**English:** For `CERTIFICATE_VERIFY_FAILED`, repair Python's CA certificates (the macOS python.org installer typically includes `Install Certificates.command`). An `HTTP 403` indicates a server refusal, not necessarily lost connectivity. If Tkinter is missing on Linux/Windows, install it using the platform guidance above.

**HTTP headers / 请求头** (used by both engine and API test):
```http
User-Agent: ShiftCorpus-Research/1.0 (academic corpus collection)
Accept: application/json
```

**注意 / Note:** This app uses the public Arctic Shift service; availability and returned corpus size are not guaranteed. The daily sampling approach is time-stratified, not a uniform random sample of all comments. The **Pause** button may interrupt the current unfinished day; all committed days are kept. Do not disable TLS verification.


### SSL certificate setup / SSL证书配置

**中文：** 如果双击启动时出现 `CERTIFICATE_VERIFY_FAILED`，通常是终端设置的 `SSL_CERT_FILE` 没有传递到新启动的GUI。新版会在有安装 `certifi` 时自动使用其CA证书，同时保留服务器证书验证。请在**启动GUI所用的同一Python环境**安装：

```bash
python3 -m pip install --upgrade certifi
```

如果是python.org的Mac Python，也可以运行 `Applications/Python 3.14/Install Certificates.command`（版本目录按实际安装版本）。安装后关闭并重新启动GUI。不要使用 `ssl._create_unverified_context()`。

**English:** When launching from a desktop shortcut, shell-exported `SSL_CERT_FILE` may not carry over. The app now automatically uses `certifi`'s trusted CA bundle if present without disabling TLS verification. Install `certifi` for the **same Python interpreter** used to launch the GUI, then restart. On python.org macOS builds, `Install Certificates.command` is another supported option. Do not bypass certificate checking.

## 5. 源代码验证 / Source tests

```bash
python3 -m py_compile shift_corpus_gui.py shift_corpus_engine.py
python3 test_gui.py
python3 test_language.py      # Requires a real display, or xvfb-run on Linux
python3 test_cross_platform.py
```
Windows: replace `python3` with `py -3`.

**中文：** 本项目已进行静态、离线参数和跨平台逻辑模拟测试，但不能在这里实测所有系统的桌面窗口或在线API请求。  
**English:** Static checks, offline argument tests and platform-logic simulations have been run. Desktop operation on each target OS and online API performance have **not** been verified here.

## 6. Network recovery and CLI resume / 网络恢复与命令行续采

The request retry policy covers timeouts (including API error payloads), connection resets, temporary service errors and rate limiting; permanent HTTP 403 and certificate failures stop without repeated day retries. Honor `Retry-After` for 429/503. The default recovery policy is bounded: after five request attempts fail, retry the current day up to three more times with 60/120/240-second cooldowns. If exhausted, resolve the service problem and resume the same run. Never treat an API error as an empty day.

命令行按天采样同样会自动保存检查点。恢复时在**原命令**末尾加 `--resume`，且保持同一个 `--out` 目录及所有研究参数不变。不要用尚未生成的 `query.json`；GUI 会自动读取原始设置。日志中的 `[saved]` 表示当天已保存，`[restored]` 表示从检查点读取，`RECOVERY` 表示正在等待自动重试。

```bash
# Example: new run / 新任务
python3 shift_corpus_engine.py --subreddit politics --after 2022-05-01 --before 2022-05-03 --half --period-days 3 --stratified-sample --sample-per-period 3 --seed 1 --out example_run
# Example: resume the SAME run / 恢复同一任务
python3 shift_corpus_engine.py --subreddit politics --after 2022-05-01 --before 2022-05-03 --half --period-days 3 --stratified-sample --sample-per-period 3 --seed 1 --out example_run --resume
```

For CLI pause, press Ctrl+C. The already committed days are retained. A completed checkpoint run is not fetched again by `--resume`. Failed/retried requests are logged; final scanned/page counters reflect the committed successful days.

**Offline regression tests / 离线回归测试:**
```bash
python3 -m unittest -v test_connection_recovery test_resume_checkpoint
python3 test_pause_resume_gui.py   # requires a desktop display; Linux headless: xvfb-run -a python3 test_pause_resume_gui.py
```

## Auto-generated window selector / 自动生成窗口选项

**中文：**「采集窗口（自动计算）」现在是下拉框。根据开始日期、结束日期、窗口长度、窗口目标采样数及最后不足窗口策略自动计算区间。选择「全部窗口（默认）」执行整个范围，或选择任意编号窗口只运行该窗口；无需手动输入 `--only-period`。修改这些参数时，下拉列表即时更新；若选中的窗口已不存在，将自动恢复「全部窗口」。最后不足窗口也单独显示实际天数和目标数量。

**English:** The **Collection window (auto-generated)** dropdown lists all inclusive, consecutive date ranges computed from the start/end dates, window length, sample target, and partial-window policy. Choose **All windows (default)** or one numbered window. The dropdown refreshes when these inputs change, preserves a still-valid selection, and falls back to All windows when a selected range no longer exists. The final partial range shows its actual days and adjusted target. The generated CLI still uses the engine's existing `--only-period` argument.

### Window selector examples / 窗口示例
For 2022-05-01 through 2026-11-20 with 180-day windows and a target of 180 per full window, the selector displays 10 windows. The last entry is 2026-10-07 through 2026-11-20 (45 days; target 45 using the proportional policy). / 当日期为2022-05-01至2026-11-20、窗口长度180天、目标每窗口180条时，下拉框会给出10个窗口，最后一个窗口为2026-10-07至2026-11-20（45天；比例采样目标45条）。

### v1.1.1 — Output README / 输出说明

The generated `README.txt` inside each newly created collection output folder now contains a complete **English section first**, followed by a complete **Chinese section**. This is produced by the collection engine, regardless of the GUI language setting. Existing output folders are not retroactively rewritten.

每次新采集的输出文件夹中，自动生成的 `README.txt` 现在采用**先英文、后中文**的完整双语说明，与 GUI 语言设置无关。已有采集文件夹不会自动被修改。
