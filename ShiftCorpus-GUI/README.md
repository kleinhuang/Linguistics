# ShiftCorpus GUI v1.2.1

ShiftCorpus GUI is a bilingual desktop app for sampling Reddit comments. The dual-source collector queries Arctic Shift first and uses PullPush for eligible dates with missing samples.

- Choose a date range, a 90-day window, and a random seed. Each full window targets 270 comments from `r/politics`.
- Monitor progress, pause a run, resume it, or regenerate exports from saved candidates.
- Automatically retry eligible request failures for dates below quota after the first pass. The completion dialog shows how many dates were retried, recovered, and still below quota.
- Export TXT, CSV, JSONL, and a per-comment index with the source archive and API endpoint. The collection report records actual counts and days below quota.

## Run the app

Open the [v1.2.1 release](https://github.com/kleinhuang/Linguistics/releases/tag/v1.2.1) and download GitHub's **Source code (zip)**. Extract the archive and use the launcher in the extracted folder. Python 3.10+ with Tkinter is required.

| Platform | Start |
| --- | --- |
| macOS | Double-click `Launch_macOS.command` or run `bash Launch_macOS.command` |
| Windows | Double-click `Launch_Windows.bat` |
| Linux | Run `./Launch_Linux.sh` |

If you use Git, clone the same version with `git clone --branch v1.2.1 https://github.com/kleinhuang/Linguistics.git ShiftCorpus`. The GUI also starts with `python3 shift_corpus_dual_gui.py` from the source folder.

## 中文

ShiftCorpus GUI 是一个中英文双语桌面工具。双源版默认先向 Arctic Shift 查询，在符合条件的缺额日期用 PullPush 补抓。

- 选择起止日期、采集窗口和随机种子。每个完整窗口为 90 天，目标为 270 条 `r/politics` 评论。
- 界面支持查看进度、暂停、恢复和离线重导出。
- 首轮结束后，自动补跑遇到可重试错误的未达标日期。完成弹窗汇报实际补跑、补回和仍缺额的天数。
- 每个窗口导出 TXT、CSV、JSONL 和逐条来源索引。采集报告记录实际导出数量和缺额。

打开 [v1.2.1 发布页](https://github.com/kleinhuang/Linguistics/releases/tag/v1.2.1)，点击 **Source code (zip)**。在 Mac 上解压后，双击 `Launch_macOS.command`。需要 Python 3.10 或更新版本及 Tkinter。

更多记录见 [更新日志](CHANGELOG.md)、[版本历史](VERSION_HISTORY.md)和[发布说明](PUBLISHING.md)。
