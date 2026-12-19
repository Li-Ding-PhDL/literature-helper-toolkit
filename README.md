# Literature Helper Toolkit（文献求助与邮件下载工具箱）

两个配套的 Windows 桌面小工具，覆盖「批量文献检索求助 → 自动收信下载文献」的完整闭环，仅限**个人学习与科研研究**用途。

| 环节 | 目录 | 工具 | 功能 |
|---|---|---|---|
| **发请求** | [`literature-request-helper/`](literature-request-helper/) | 文献求助助手 | 读取 Excel 文献清单，在 ScholarHub 批量检索并提交「文献求助」（支持多 QQ 邮箱轮换、去重、单邮箱每日 50 次自查上限） |
| **收结果** | [`literature-mail-downloader/`](literature-mail-downloader/) | 文献邮件下载器 | 只读连接 QQ 邮箱 IMAP，解析「文献互助•成功」回信并自动跟随中转页下载全文，下载前与本地已有文献查重 |

## 快速使用（推荐：直接下载 exe）

前往本仓库 **[Releases (v1.0.0)](https://github.com/Li-Ding-PhDL/literature-helper-toolkit/releases/tag/v1.0.0)** 页面下载对应可执行文件，双击即可运行，无需安装 Python / Node.js：

- [`literature-request-helper-v1.0.0.exe`](https://github.com/Li-Ding-PhDL/literature-helper-toolkit/releases/download/v1.0.0/literature-request-helper-v1.0.0.exe)（文献求助助手_单文件修复版）— 已内置 Node.js 运行时与 Playwright 组件，直接调用本机 Microsoft Edge 浏览器。
- [`literature-mail-downloader-v1.0.0.exe`](https://github.com/Li-Ding-PhDL/literature-helper-toolkit/releases/download/v1.0.0/literature-mail-downloader-v1.0.0.exe)（文献邮件下载器）— 独立桌面程序，使用前需在 QQ 邮箱网页版开启 IMAP/SMTP 服务并获取授权码。

![文献求助助手主界面](docs/request-helper-ui.png)

## 工具一：文献求助助手（`literature-request-helper/`）

- 读取 `.xlsx` 清单指定工作表、题目列与起始行号，自动按题目去重。
- 启动本机 Edge 浏览器并打开你填写的 HTTPS ScholarHub 搜索页（首次使用须**人工登录并阅读、同意平台求助条款**后点击继续）。
- 逐条检索文献，检查前两条可见结果中可用的「文献求助」按钮，打开弹窗并核对题名一致后填写收件 QQ 邮箱、勾选条款并提交。
- 防重复与额度控制：
  - 记录写入 `%LOCALAPPDATA%\ScholarHub助手\`（从源码运行时写入程序所在目录）下的 `处理记录.jsonl` 与 `求助提交计数.jsonl`；
  - 已有提交记录的题目自动跳过；
  - 内置**单邮箱每日 50 次**（按 `Asia/Shanghai` 日期统计）上限，填入多个 QQ 邮箱时用满自动切换下一个；识别到平台限额提示时立即停止。
- 运行结束生成 `最近一次检索统计.txt`。

**从源码运行：**

```bash
cd literature-request-helper
pip install -r requirements.txt
# 需预先安装 Node.js（含 npm），首次运行时自动安装 playwright@1.55.1
pythonw 文献求助助手.pyw
# 或双击 启动.cmd
```

也可通过命令行启动：

```bash
python run.py
```

## 工具二：文献邮件下载器（`literature-mail-downloader/`）

详见 [`literature-mail-downloader/使用说明.md`](literature-mail-downloader/使用说明.md)。

- 通过 IMAP（`BODY.PEEK`，只读模式）读取 QQ 邮箱收件箱中最近 N 天（默认 14 天）的回信，**不修改已读状态、不删除邮件**。
- 自动定位回信中的「点击下载 / 下载全文」按钮，并请求中转页只读接口获取真实下载地址（**不会触发「采纳」或「驳回」**）。
- 下载前按归一化题目与指定查重文件夹（支持子文件夹）中的 `.pdf` / `.caj` / `.kdh` / `.nh` 查重，避免重复下载。
- 提供「预览（不下载）」「开始下载」「停止」与彩色结果表格，双击表格行可打开文件；所有记录保存于程序所在目录的 `下载记录.csv` 与 `已处理邮件.json`。
- 非 PDF 链接（如需要登录或验证的网页）会保存为 `需手动_题目.html` 并在表格中标黄提醒。

**从源码运行：**

```bash
cd literature-mail-downloader
pip install -r requirements.txt
python 文献邮件下载器_源码.py
# 运行内置解析自测
python 文献邮件下载器_源码.py --selftest
```

## 隐私与合规说明

1. **所有配置与记录仅存本机**：邮箱、QQ 邮箱授权码、浏览器登录态、处理记录、下载记录均只保存在本地，不会上传到任何第三方服务器。
2. **切勿分享本地运行文件**：运行后生成的 `设置.json`（含邮箱与授权码）、`下载记录.csv`、`已处理邮件.json`、`处理记录.jsonl`、`求助提交计数.jsonl` 及 `log/` 目录已加入 `.gitignore`，请勿提交或外传。
3. **仅限个人学习研究**：工具只做页面级自动化与只读邮件拉取，不破解、不绕过任何平台机制；使用前请自行阅读并遵守平台服务条款与每日限额。
4. **文献版权**：通过互助获得的文献仅供个人学习研究，请勿传播或商用。

## License

MIT License — 详见 [LICENSE](LICENSE)。
