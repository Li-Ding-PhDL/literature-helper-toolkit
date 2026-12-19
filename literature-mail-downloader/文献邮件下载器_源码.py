# -*- coding: utf-8 -*-
"""
文献邮件下载器 v1.1(2026-09-30: 回信里的"点击下载"→中转页→下载全文 自动跟随)
从 QQ 邮箱读取"文献互助•成功"回信, 自动下载全文到指定文件夹; 下载前按题目与已有文献查重。
- 邮件只读(IMAP BODY.PEEK): 不改已读状态, 不删除邮件
- 设置、下载记录、已处理邮件清单都保存在本程序所在文件夹
"""
import csv, datetime as dt, email, imaplib, json, os, queue, re, subprocess, sys, threading, time
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP = "文献邮件下载器"
VER = "v1.1"
HERE = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
LIT_DIR = os.path.dirname(HERE)                                   # 上一级目录（默认下载到同级「邮件新下载」文件夹）
CFG_FILE = os.path.join(HERE, "设置.json")
DONE_FILE = os.path.join(HERE, "已处理邮件.json")
LOG_FILE = os.path.join(HERE, "下载记录.csv")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
DEF = {"邮箱": "", "授权码": "", "记住授权码": True, "下载到": os.path.join(LIT_DIR, "邮件新下载"),
       "查重文件夹": [LIT_DIR], "包含子文件夹": True, "最近几天": 14, "主题关键词": "文献互助 成功",
       "IMAP服务器": "imap.qq.com", "端口": 993}


# ================================================================ 解析与下载(与界面无关)
def dec(s):
    if s is None:
        return ""
    try:
        return str(make_header(decode_header(s)))
    except Exception:
        return str(s)


def title_from_subject(subj):
    t = re.sub(r"^\s*(回复|Re|RE|答复)\s*[:：]\s*", "", subj)
    m = re.search(r"\]\s*[-－—]\s*(.+)$", t)
    return (m.group(1) if m else t).strip()


def html_of(msg):
    parts = []
    for p in (msg.walk() if msg.is_multipart() else [msg]):
        if p.get_content_type() in ("text/html", "text/plain") and not p.get_filename():
            try:
                raw = p.get_payload(decode=True) or b""
                parts.append((p.get_content_type(), raw.decode(p.get_content_charset() or "utf-8", errors="replace")))
            except Exception:
                pass
    parts.sort(key=lambda x: x[0] != "text/html")
    return parts[0][1] if parts else ""


def find_link(body):
    exp = ""
    m = re.search(r"有效期为[^（(]*[（(]\s*([^)）]+)[)）]", re.sub(r"<[^>]+>", "", body))
    if m:
        exp = m.group(1).replace("止", "").strip()
    # v1.1: 回信正文里的蓝色按钮是"点击下载"(指向 huicece.com/delivery-give 中转页), "下载全文"在中转页上;
    #       按 ①"点击下载/下载全文"按钮 → ②任何 delivery-give 链接 → ③正文纯文本里的 delivery-give 网址 的顺序找
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(body, "html.parser")
        links = [(a.get_text(strip=True), a["href"].strip()) for a in soup.find_all("a", href=True)]
    except ImportError:
        links = [(re.sub(r"<[^>]+>", "", t).strip(), h.replace("&amp;", "&"))
                 for h, t in re.findall(r'<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', body, re.S)]
    for key in ("点击下载", "下载全文"):
        for txt, h in links:
            if key in txt and h.startswith("http"):
                return h, exp
    for txt, h in links:
        if re.search(r"delivery-give|file-download|download|\.pdf|fulltext", h, re.I) and h.startswith("http"):
            return h, exp
    m = re.search(r"https?://[^\s\"'<>]*delivery-give\?[^\s\"'<>]+", body.replace("&amp;", "&"))
    if m:
        return m.group(0), exp
    return "", exp


def resolve_link(s, url):
    """把邮件里的链接换成真正的文件地址。
    delivery-give 中转页是脚本生成的, 其"下载全文"地址来自只读接口 /mail-down-web/ce/hg (与网页脚本同一请求);
    只读取, 不触发"采纳/驳回"。返回 (文件地址, 说明); 文件地址为空表示不能下载, 说明给出原因。"""
    from urllib.parse import urlsplit, urljoin
    import random
    if "delivery-give" not in url:                      # 可能先经过跳转, 跟随一次看落到哪
        try:
            r = s.get(url, timeout=30, allow_redirects=True, stream=True)
            ct = r.headers.get("Content-Type", "")
            if "text/html" not in ct or "delivery-give" not in r.url:
                r.close(); return url, ""
            url = r.url; r.close()
        except Exception:
            return url, ""
    sp = urlsplit(url)
    api = f"{sp.scheme}://{sp.netloc}/mail-down-web/ce/hg?{sp.query}&_so=at&_={random.random()}"
    j = s.get(api, timeout=30, headers={"Referer": url}).json()
    b = j.get("body") or {}
    st = (b.get("giveResult") or {}).get("status", -1)
    if st not in (1, 5, 6):
        return "", "对方未提供全文或该求助已关闭"
    if b.get("downloadUrlExpire"):
        return "", "链接已过期(有效期 7 天)"
    du = b.get("downloadUrl") or ""
    if not du:
        return "", "中转页没有给出下载地址"
    return urljoin(url, du), ""


def norm_title(s):
    s = os.path.splitext(os.path.basename(s))[0]
    s = re.sub(r"^\s*\d+\s*[.．、_-]\s*", "", s)
    return re.sub(r"[^0-9a-z一-鿿]", "", s.lower())


def safe_name(t, maxlen=150):
    t = re.sub(r'[\\/:*?"<>|\r\n\t]', " ", t)
    t = re.sub(r"\s+", " ", t).strip().rstrip(".")
    return t[:maxlen] or "untitled"


def existing_titles(dirs, recursive=True):
    idx = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        walker = os.walk(d) if recursive else [(d, [], os.listdir(d))]
        for root, _, files in walker:
            for fn in files:
                if fn.lower().endswith((".pdf", ".caj", ".kdh", ".nh")):
                    k = norm_title(fn)
                    if len(k) >= 12:
                        idx.setdefault(k, os.path.join(root, fn))
    return idx


def match_existing(title, idx):
    k = norm_title(title)
    if not k:
        return ""
    if k in idx:
        return idx[k]
    if len(k) >= 30:
        for kk, path in idx.items():
            n = min(len(k), len(kk), 60)
            if n >= 30 and k[:n] == kk[:n]:
                return path
    return ""


def download(url, title, save_dir):
    import requests
    s = requests.Session(); s.headers.update({"User-Agent": UA})
    url, why = resolve_link(s, url)
    if not url:
        return "过期", why
    r = s.get(url, timeout=120, allow_redirects=True); r.raise_for_status()
    data = r.content; cd = r.headers.get("Content-Disposition", ""); ext = ".pdf"
    m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", cd, re.I)
    if m:
        e = os.path.splitext(requests.utils.unquote(m.group(1)))[1].lower()
        if e in (".pdf", ".caj", ".kdh", ".nh", ".zip"):
            ext = e
    base = safe_name(title)
    if data[:4] == b"%PDF":
        ext = ".pdf"
    elif ext == ".pdf":
        path = os.path.join(save_dir, "需手动_" + base + ".html")
        with open(path, "wb") as f:
            f.write(data)
        return "需手动", path
    path = os.path.join(save_dir, base + ext); k = 2
    while os.path.exists(path):
        path = os.path.join(save_dir, f"{base} ({k}){ext}"); k += 1
    with open(path, "wb") as f:
        f.write(data)
    return "已下载", path


def load_json(p, dv):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return dv


def log_row(row):
    new = not os.path.exists(LOG_FILE)
    with open(LOG_FILE, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["处理时间", "邮件日期", "文献题目", "结果", "文件", "链接有效期至", "说明"])
        w.writerow(row)


def login(cfg):
    M = imaplib.IMAP4_SSL(cfg["IMAP服务器"], int(cfg["端口"]))
    try:
        M.login(cfg["邮箱"].strip(), cfg["授权码"].strip())
    except imaplib.IMAP4.error as e:
        raise RuntimeError("登录失败：请检查邮箱地址与授权码（授权码不是 QQ 密码），并确认已在 QQ 邮箱开启 IMAP 服务。\n" + str(e))
    return M


def worker(cfg, dry, post, stop):
    """在后台线程运行; post(kind, data) 把日志/表格行/汇总送回界面。"""
    now = lambda: dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    save_dir = cfg["下载到"]; os.makedirs(save_dir, exist_ok=True)
    kws = [k for k in re.split(r"[\s,，;；]+", cfg["主题关键词"]) if k]
    idx = existing_titles([save_dir] + list(cfg["查重文件夹"]), cfg["包含子文件夹"])
    done = load_json(DONE_FILE, {})
    post("log", f"📂 下载到：{save_dir}")
    post("log", f"🔎 查重范围内已有 {len(idx)} 篇文献")
    post("log", f"📬 连接 {cfg['IMAP服务器']}，读取最近 {cfg['最近几天']} 天的邮件……")
    M = login(cfg)
    M.select("INBOX", readonly=True)
    since = (dt.date.today() - dt.timedelta(days=int(cfg["最近几天"]))).strftime("%d-%b-%Y")
    _, ids = M.search(None, "SINCE", since)
    ids = ids[0].split() if ids and ids[0] else []
    post("log", f"   共 {len(ids)} 封邮件，逐封检查主题（关键词：{'、'.join(kws)}）")
    c = dict(ok=0, exist=0, skip=0, man=0, fail=0)
    for n, i in enumerate(ids, 1):
        if stop.is_set():
            post("log", "⏹ 已停止"); break
        post("progress", (n, len(ids)))
        _, hd = M.fetch(i, "(BODY.PEEK[HEADER.FIELDS (SUBJECT MESSAGE-ID DATE)])")
        h = email.message_from_bytes(hd[0][1]); subj = dec(h.get("Subject"))
        if not all(k in subj for k in kws):
            continue
        mid = (h.get("Message-ID") or subj).strip(); title = title_from_subject(subj)
        try:
            mdate = parsedate_to_datetime(h.get("Date")).strftime("%Y-%m-%d %H:%M")
        except Exception:
            mdate = ""
        if mid in done:
            c["skip"] += 1; post("row", (mdate, title, "以前已处理", "", done[mid].get("file", ""))); continue
        ex = match_existing(title, idx)
        if ex:
            c["exist"] += 1; post("row", (mdate, title, "已有，跳过", "", ex))
            if not dry:
                done[mid] = {"title": title, "result": "已存在", "file": ex}
                log_row([now(), mdate, title, "已存在", ex, "", ""])
            continue
        _, bd = M.fetch(i, "(BODY.PEEK[])")
        url, exp = find_link(html_of(email.message_from_bytes(bd[0][1])))
        if not url:
            c["fail"] += 1; post("row", (mdate, title, "没找到下载链接", exp, ""))
            if not dry:
                log_row([now(), mdate, title, "无链接", "", exp, "正文里没有'下载全文'链接"])
            continue
        if dry:
            c["ok"] += 1; post("row", (mdate, title, "将下载", exp, "")); continue
        try:
            res, path = download(url, title, save_dir)
            if res == "已下载":
                c["ok"] += 1; done[mid] = {"title": title, "result": res, "file": path}; idx[norm_title(title)] = path
            elif res == "过期":                         # 过期/未提供全文: 以后也下不了, 记为已处理, 说明放在"文件"列
                c["fail"] += 1; done[mid] = {"title": title, "result": path, "file": ""}
                res = "无法下载"
            else:
                c["man"] += 1
            post("row", (mdate, title, res, exp, path)); log_row([now(), mdate, title, res, path, exp, ""])
        except Exception as e:
            c["fail"] += 1; post("row", (mdate, title, "下载失败", exp, str(e)[:120]))
            log_row([now(), mdate, title, "失败", "", exp, str(e)[:200]])
        with open(DONE_FILE, "w", encoding="utf-8") as f:
            json.dump(done, f, ensure_ascii=False, indent=1)
        time.sleep(1.0)
    try:
        M.logout()
    except Exception:
        pass
    verb = "将下载" if dry else "已下载"
    post("done", f"{'【预览】' if dry else ''}{verb} {c['ok']} 篇 ｜ 已有跳过 {c['exist']} ｜ 以前处理过 {c['skip']} ｜ 需手动 {c['man']} ｜ 失败 {c['fail']}")


# ================================================================ 界面
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{APP} {VER} — 文献互助邮件自动下载")
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight(); self.geometry(f"{int(sw*0.80)}x{int(sh*0.82)}+{int(sw*0.10)}+{int(sh*0.05)}"); self.minsize(int(sw*0.55), int(sh*0.6))
        self.option_add("*Font", ("Microsoft YaHei UI", 10))
        st = ttk.Style(self)
        try:
            st.theme_use("vista")
        except Exception:
            pass
        st.configure("Treeview", rowheight=26); st.configure("Treeview.Heading", font=("Microsoft YaHei UI", 10, "bold"))
        st.configure("Big.TButton", font=("Microsoft YaHei UI", 10, "bold"), padding=6)
        self.cfg = {**DEF, **load_json(CFG_FILE, {})}
        self.q = queue.Queue(); self.stop = threading.Event(); self.th = None
        self._build(); self.after(150, self._poll)
        self.protocol("WM_DELETE_WINDOW", self._close)

    # ---------- 布局
    def _build(self):
        pad = dict(padx=8, pady=4)
        top = ttk.Frame(self); top.pack(fill="x", padx=10, pady=(10, 4))
        f1 = ttk.LabelFrame(top, text=" ① 邮箱设置 "); f1.pack(side="left", fill="both", expand=False, padx=(0, 6))
        self.v_mail = tk.StringVar(value=self.cfg["邮箱"]); self.v_code = tk.StringVar(value=self.cfg["授权码"])
        self.v_show = tk.BooleanVar(value=False); self.v_keep = tk.BooleanVar(value=self.cfg["记住授权码"])
        ttk.Label(f1, text="QQ 邮箱").grid(row=0, column=0, sticky="e", **pad)
        ttk.Entry(f1, textvariable=self.v_mail, width=30).grid(row=0, column=1, columnspan=2, sticky="we", **pad)
        ttk.Label(f1, text="授权码").grid(row=1, column=0, sticky="e", **pad)
        self.e_code = ttk.Entry(f1, textvariable=self.v_code, width=30, show="•"); self.e_code.grid(row=1, column=1, columnspan=2, sticky="we", **pad)
        ttk.Checkbutton(f1, text="显示", variable=self.v_show, command=lambda: self.e_code.config(show="" if self.v_show.get() else "•")).grid(row=1, column=3, sticky="w")
        ttk.Checkbutton(f1, text="记住授权码（只存在本机）", variable=self.v_keep).grid(row=2, column=1, sticky="w", **pad)
        ttk.Button(f1, text="测试连接", command=self._test).grid(row=2, column=2, sticky="we", **pad)
        ttk.Button(f1, text="如何获取授权码？", command=self._howto).grid(row=2, column=3, sticky="w", **pad)
        f1.columnconfigure(1, weight=1)

        f2 = ttk.LabelFrame(top, text=" ② 下载设置 "); f2.pack(side="left", fill="both", expand=True, padx=(6, 0))
        self.v_dir = tk.StringVar(value=self.cfg["下载到"])
        ttk.Label(f2, text="下载到").grid(row=0, column=0, sticky="e", **pad)
        ttk.Entry(f2, textvariable=self.v_dir).grid(row=0, column=1, sticky="we", **pad)
        ttk.Button(f2, text="选择…", command=self._pick_dir).grid(row=0, column=2, **pad)
        ttk.Button(f2, text="打开", command=lambda: self._open(self.v_dir.get())).grid(row=0, column=3, **pad)
        ttk.Label(f2, text="查重文件夹").grid(row=1, column=0, sticky="ne", **pad)
        self.lb = tk.Listbox(f2, height=3, activestyle="none"); self.lb.grid(row=1, column=1, sticky="we", **pad)
        for d in self.cfg["查重文件夹"]:
            self.lb.insert("end", d)
        bx = ttk.Frame(f2); bx.grid(row=1, column=2, columnspan=2, sticky="n")
        ttk.Button(bx, text="添加…", command=self._add_dup).pack(fill="x", pady=1)
        ttk.Button(bx, text="移除", command=lambda: [self.lb.delete(i) for i in reversed(self.lb.curselection())]).pack(fill="x", pady=1)
        row = ttk.Frame(f2); row.grid(row=2, column=1, columnspan=3, sticky="w", **pad)
        self.v_sub = tk.BooleanVar(value=self.cfg["包含子文件夹"]); self.v_days = tk.IntVar(value=int(self.cfg["最近几天"])); self.v_kw = tk.StringVar(value=self.cfg["主题关键词"])
        ttk.Checkbutton(row, text="查重包含子文件夹", variable=self.v_sub).pack(side="left")
        ttk.Label(row, text="   最近").pack(side="left"); ttk.Spinbox(row, from_=1, to=90, width=4, textvariable=self.v_days).pack(side="left"); ttk.Label(row, text="天").pack(side="left")
        ttk.Label(f2, text="主题关键词").grid(row=3, column=0, sticky="e", **pad)
        ttk.Entry(f2, textvariable=self.v_kw).grid(row=3, column=1, sticky="we", **pad)
        ttk.Label(f2, text="（主题同时含这些词才处理，用空格分隔）", foreground="#555555").grid(row=3, column=2, columnspan=2, sticky="w")
        f2.columnconfigure(1, weight=1)

        bar = ttk.Frame(self); bar.pack(fill="x", padx=10, pady=6)
        self.b_prev = ttk.Button(bar, text="🔍 预览（不下载）", style="Big.TButton", command=lambda: self._start(True)); self.b_prev.pack(side="left", padx=(0, 6))
        self.b_run = ttk.Button(bar, text="⬇ 开始下载", style="Big.TButton", command=lambda: self._start(False)); self.b_run.pack(side="left", padx=6)
        self.b_stop = ttk.Button(bar, text="⏹ 停止", command=self.stop.set, state="disabled"); self.b_stop.pack(side="left", padx=6)
        ttk.Button(bar, text="📄 下载记录", command=lambda: self._open(LOG_FILE)).pack(side="right")
        ttk.Button(bar, text="📂 打开下载文件夹", command=lambda: self._open(self.v_dir.get())).pack(side="right", padx=6)
        self.pb = ttk.Progressbar(bar, length=220, mode="determinate"); self.pb.pack(side="right", padx=12)

        mid = ttk.Frame(self); mid.pack(fill="both", expand=True, padx=10)
        cols = ("日期", "题目", "结果", "有效期至", "文件")
        self.tv = ttk.Treeview(mid, columns=cols, show="headings")
        for c, w, stc in zip(cols, (170, 560, 120, 190, 320), (False, True, False, False, True)):
            self.tv.heading(c, text=c); self.tv.column(c, width=w, minwidth=w if not stc else 120, stretch=stc, anchor="w" if c in ("题目", "文件") else "center")
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tv.yview); self.tv.configure(yscrollcommand=sb.set)
        self.tv.pack(side="left", fill="both", expand=True); sb.pack(side="right", fill="y")
        self.tv.bind("<Double-1>", self._row_open)
        for tag, col in (("ok", "#e8f5e9"), ("skip", "#f4f6f9"), ("warn", "#fff4e0"), ("bad", "#fde8e8"), ("plan", "#e8f0fb")):
            self.tv.tag_configure(tag, background=col)

        lf = ttk.LabelFrame(self, text=" 运行日志 "); lf.pack(fill="x", padx=10, pady=(6, 4))
        self.txt = tk.Text(lf, height=7, wrap="word", font=("Consolas", 9), bg="#fbfcfe", relief="flat"); self.txt.pack(fill="x", padx=4, pady=4)
        self.v_stat = tk.StringVar(value="就绪。第一次使用请先填写邮箱与授权码，点“测试连接”。双击表格里的某一行可打开该文件。")
        ttk.Label(self, textvariable=self.v_stat, anchor="w", foreground="#1f4e79").pack(fill="x", padx=12, pady=(0, 8))

    # ---------- 动作
    def _gather(self):
        cfg = dict(self.cfg)
        cfg.update({"邮箱": self.v_mail.get().strip(), "授权码": self.v_code.get().strip(), "记住授权码": self.v_keep.get(),
                    "下载到": self.v_dir.get().strip(), "查重文件夹": list(self.lb.get(0, "end")), "包含子文件夹": self.v_sub.get(),
                    "最近几天": max(1, int(self.v_days.get() or 14)), "主题关键词": self.v_kw.get().strip() or "文献互助 成功"})
        return cfg

    def _save(self, cfg):
        c = dict(cfg)
        if not c["记住授权码"]:
            c["授权码"] = ""
        with open(CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(c, f, ensure_ascii=False, indent=2)

    def _check(self, cfg):
        if not cfg["邮箱"] or not cfg["授权码"]:
            messagebox.showwarning(APP, "请先填写 QQ 邮箱和授权码。\n授权码不是 QQ 密码，点“如何获取授权码？”查看步骤。"); return False
        if not cfg["下载到"]:
            messagebox.showwarning(APP, "请先选择下载到哪个文件夹。"); return False
        return True

    def _test(self):
        cfg = self._gather()
        if not self._check(cfg):
            return
        self._save(cfg); self._log("🔌 测试连接……")
        def t():
            try:
                M = login(cfg); M.select("INBOX", readonly=True)
                since = (dt.date.today() - dt.timedelta(days=cfg["最近几天"])).strftime("%d-%b-%Y")
                _, ids = M.search(None, "SINCE", since); n = len(ids[0].split()) if ids and ids[0] else 0; M.logout()
                self.q.put(("info", f"✅ 连接成功：最近 {cfg['最近几天']} 天收件箱里有 {n} 封邮件。"))
            except Exception as e:
                self.q.put(("error", str(e)))
        threading.Thread(target=t, daemon=True).start()

    def _start(self, dry):
        if self.th and self.th.is_alive():
            return
        cfg = self._gather()
        if not self._check(cfg):
            return
        self._save(cfg); self.stop.clear()
        for r in self.tv.get_children():
            self.tv.delete(r)
        self.pb["value"] = 0
        for b in (self.b_prev, self.b_run):
            b.config(state="disabled")
        self.b_stop.config(state="normal")
        self.v_stat.set("预览中……" if dry else "下载中……")
        def t():
            try:
                worker(cfg, dry, lambda k, d: self.q.put((k, d)), self.stop)
            except Exception as e:
                self.q.put(("error", str(e))); self.q.put(("done", "出错，已停止。"))
        self.th = threading.Thread(target=t, daemon=True); self.th.start()

    def _poll(self):
        try:
            while True:
                k, d = self.q.get_nowait()
                if k == "log":
                    self._log(d)
                elif k == "row":
                    res = d[2]
                    tag = "ok" if res == "已下载" else "plan" if res == "将下载" else "skip" if ("跳过" in res or "以前" in res) else "warn" if res == "需手动" else "bad"
                    self.tv.insert("", "end", values=d, tags=(tag,)); self.tv.yview_moveto(1)
                elif k == "progress":
                    self.pb["maximum"] = max(d[1], 1); self.pb["value"] = d[0]
                elif k == "info":
                    self._log(d); messagebox.showinfo(APP, d)
                elif k == "error":
                    self._log("❌ " + d); messagebox.showerror(APP, d)
                elif k == "done":
                    self._log("📊 " + d); self.v_stat.set(d)
                    for b in (self.b_prev, self.b_run):
                        b.config(state="normal")
                    self.b_stop.config(state="disabled")
        except queue.Empty:
            pass
        self.after(150, self._poll)

    def _log(self, s):
        self.txt.insert("end", f"[{dt.datetime.now().strftime('%H:%M:%S')}] {s}\n"); self.txt.see("end")

    def _pick_dir(self):
        d = filedialog.askdirectory(initialdir=self.v_dir.get() or LIT_DIR, title="选择下载到的文件夹")
        if d:
            self.v_dir.set(os.path.normpath(d))

    def _add_dup(self):
        d = filedialog.askdirectory(initialdir=LIT_DIR, title="添加查重文件夹")
        if d and os.path.normpath(d) not in self.lb.get(0, "end"):
            self.lb.insert("end", os.path.normpath(d))

    def _open(self, p):
        if p and os.path.exists(p):
            os.startfile(p)
        else:
            messagebox.showinfo(APP, "还没有这个文件或文件夹：\n" + str(p))

    def _row_open(self, _e):
        sel = self.tv.selection()
        if sel:
            p = self.tv.item(sel[0], "values")[4]
            if p and os.path.exists(p):
                os.startfile(p)

    def _howto(self):
        messagebox.showinfo(APP, "获取 QQ 邮箱授权码：\n\n1. 在电脑上打开 QQ 邮箱网页，进入“设置 › 账号”（新版为“设置 › 账号与安全”）。\n"
                            "2. 找到“POP3/IMAP/SMTP/Exchange/CardDAV 服务”，开启“IMAP/SMTP 服务”。\n"
                            "3. 按提示用手机验证后，页面会显示一串授权码，复制到本软件的“授权码”框。\n\n"
                            "授权码能读取邮箱，只保存在本机；不用时可在 QQ 邮箱设置里删除。")

    def _close(self):
        try:
            self._save(self._gather())
        except Exception:
            pass
        self.destroy()


def selftest():
    assert title_from_subject("回复: [文献互助•成功]-Sample study on composite material behavior") == "Sample study on composite material behavior"
    url, exp = find_link('<p>文献全文：<a href="https://example.org/dl?id=1&amp;t=a">下载全文</a> 有效期为 7 天（2026-10-04 21:14:12止），请及时下载。</p>')
    assert url == "https://example.org/dl?id=1&t=a" and exp.startswith("2026-10-04"), (url, exp)
    url, exp = find_link('<p>有效期为 <a>7</a> 天（2026-10-04 21:17:58 止）</p><a href="https://mail-ddp-sc102.huicece.com/delivery-give?_hri=1&amp;_gri=2&amp;c=AB"><span>点击下载</span></a>'
                         '<a href="https://mail-ddp-sc102.huicece.com/delivery-give?_hri=1&amp;_gri=2&amp;c=AB">https://mail-ddp-sc102.huicece.com/delivery-give?...</a>')
    assert url == "https://mail-ddp-sc102.huicece.com/delivery-give?_hri=1&_gri=2&c=AB" and exp.startswith("2026-10-04"), (url, exp)
    idx = {norm_title("12.Sample study on composite material behavior.pdf"): "x.pdf"}
    assert match_existing("Sample study on composite material behavior", idx) == "x.pdf"
    return "自测通过"


if __name__ == "__main__":
    try:                                                              # 高 DPI 屏幕上文字清晰、坐标正确
        import ctypes; ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    if "--selftest" in sys.argv:
        print(selftest()); sys.exit(0)
    app = App()
    if "--shot" in sys.argv:                                         # 开发用: 渲染界面并截图后退出
        def shot():
            for r in [("2026-09-27 21:08", "Sample study on composite material behavior", "已有，跳过", "", os.path.join(LIT_DIR, "sample study on composite material behavior.pdf")),
                      ("2026-09-27 21:10", "Experimental analysis of recycled aggregate performance", "将下载", "2026-10-04 21:14:12", ""),
                      ("2026-09-27 21:12", "Numerical modeling of structural durability under cyclic loads", "需手动", "2026-10-04 21:20:03", "需手动_….html")]:
                app.q.put(("row", r))
            app.q.put(("log", "📂 下载到：示例")); app.update()
            def grab():
                from PIL import ImageGrab
                app.attributes("-topmost", True); app.lift(); app.update(); time.sleep(0.4); app.update(); x, y = app.winfo_rootx(), app.winfo_rooty()
                ImageGrab.grab((x, y, x + app.winfo_width(), y + app.winfo_height())).save(sys.argv[-1]); app.destroy()
            app.after(900, grab)
        app.after(300, shot)
    app.mainloop()
