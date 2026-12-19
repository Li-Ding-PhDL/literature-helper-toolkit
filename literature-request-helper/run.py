import json
import mimetypes
import os
import subprocess
import tempfile
from pathlib import Path
from tkinter import Tk, filedialog

mimetypes.MimeTypes.read_windows_registry = lambda *args: None
from openpyxl import load_workbook
from openpyxl.utils.cell import column_index_from_string

Tk().withdraw()
path = filedialog.askopenfilename(title="选择文献清单", filetypes=[("Excel", "*.xlsx")])
if not path:
    raise SystemExit
book = load_workbook(path, read_only=True, data_only=True)
print("工作表：", " / ".join(book.sheetnames))
sheet = book[input("工作表名（回车选第一张）：").strip() or book.sheetnames[0]]
column = input("题目列（例如 C 或 3，默认 C）：").strip().upper() or "C"
index = int(column) if column.isdecimal() else column_index_from_string(column)
if not 1 <= index <= sheet.max_column:
    raise ValueError("题目列超出范围")
start = int(input("首条题目行号（默认 2）：") or 2)
titles = list(dict.fromkeys(str(row[0]).strip() for row in sheet.iter_rows(min_row=start,min_col=index,max_col=index,values_only=True) if row[0] and str(row[0]).strip()))
book.close()
import shutil
local = Path(__file__).resolve().parent
module = local/"node_modules/playwright/index.mjs"
node = shutil.which("node")
if not module.exists():
    npm = shutil.which("npm.cmd")
    if not npm or not node:
        raise SystemExit("请先安装 Node.js（含 npm），再启动助手。")
    print("首次运行：正在安装 Playwright，浏览器使用本机 Edge。", flush=True)
    subprocess.run([npm,"install","--no-save","--ignore-scripts","playwright@1.55.1"],cwd=local,check=True)
with tempfile.TemporaryDirectory() as temp:
    queue = Path(temp)/"queue.json"
    queue.write_text(json.dumps(titles), encoding="utf8")
    subprocess.run([str(node),str(local/"助手.mjs"),str(queue),module.as_uri()],check=True)
