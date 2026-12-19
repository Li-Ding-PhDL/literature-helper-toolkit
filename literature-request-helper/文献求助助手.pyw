import os, sys, subprocess, tempfile, threading, queue, json, shutil, re, mimetypes
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
mimetypes.MimeTypes.read_windows_registry=lambda *args:None
from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string

base=Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent
bundle=Path(getattr(sys,'_MEIPASS',base))
embedded_node=bundle/'runtime/node.exe'
bundled=embedded_node.is_file()
resources=bundle if bundled else base
workdir=Path(os.environ['LOCALAPPDATA'])/'ScholarHub助手' if bundled else base
module=resources/'node_modules/playwright/index.mjs'

if bundled and sys.argv[1:]==['--self-check']:
    assert all((resources/name).is_file() for name in ('助手.mjs','汇总.mjs'))
    subprocess.run(
        [str(embedded_node),'--input-type=module','-e',
         'import(process.argv[1]).then(m=>{if(!m.chromium)process.exit(1)})',module.as_uri()],
        cwd=resources,check=True,creationflags=0x08000000,
    )
    subprocess.run(
        [str(embedded_node),'--check',str(resources/'助手.mjs')],
        cwd=resources,check=True,creationflags=0x08000000,
    )
    raise SystemExit(0)

root=tk.Tk()
root.title('文献求助助手 · ScholarHub')
frame=ttk.Frame(root,padding=20)
frame.pack(fill='both',expand=True)
frame.columnconfigure(1,weight=1)
ttk.Label(frame,text='Excel 文献检索与求助',font=('Microsoft YaHei UI',16)).grid(row=0,columnspan=3,sticky='w',pady=8)
fields=[]
for row,(label,value) in enumerate([('Excel 文件',''),('工作表',''),('题目列','C'),('首条题目行号','2'),('ScholarHub 搜索页网址',''),('收件 QQ 邮箱','')],1):
    var=tk.StringVar(value=value)
    fields.append(var)
    ttk.Label(frame,text=label).grid(row=row,column=0,sticky='w',padx=5)
    widget=ttk.Combobox(frame,textvariable=var,state='readonly') if row==2 else ttk.Entry(frame,textvariable=var,width=55)
    widget.grid(row=row,column=1,sticky='ew',pady=4)
    if row==2: sheets=widget
def browse():
    name=filedialog.askopenfilename(filetypes=[('Excel','*.xlsx')])
    if not name:return
    try:
        book=load_workbook(name,read_only=True); sheets['values']=book.sheetnames;fields[1].set(book.sheetnames[0]);book.close();fields[0].set(name)
    except Exception as exc:messagebox.showerror('无法读取',str(exc))
ttk.Button(frame,text='选择…',command=browse).grid(row=1,column=2)
events=queue.Queue()
proc=None
def worker(titles,url,email):
    global proc
    try:
        node=str(embedded_node) if bundled else shutil.which('node')
        if not node:raise RuntimeError('未找到 Node.js，请先安装。')
        if not module.exists():
            if bundled:raise RuntimeError('安装包内缺少浏览器组件，请重新获取 EXE。')
            events.put('首次运行：安装浏览器组件…')
            subprocess.run([shutil.which('npm.cmd') or 'npm.cmd','install','--no-save','--ignore-scripts','playwright@1.55.1'],cwd=base,check=True,creationflags=0x08000000)
        workdir.mkdir(parents=True,exist_ok=True)
        if bundled:events.put(f'求助记录保存在 {workdir}')
        with tempfile.TemporaryDirectory() as temp:
            file=Path(temp)/'queue.json';file.write_text(json.dumps(titles),encoding='utf8')
            proc=subprocess.Popen([node,str(resources/'助手.mjs'),str(file),module.as_uri()],cwd=workdir,env=dict(os.environ,SCHOLAR_URL=url,SCHOLAR_MAIL=email),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf8',errors='replace',creationflags=0x08000000)
            for line in proc.stdout:events.put(line.strip())
            events.put('运行已结束，请查看逐项记录。' if proc.wait()==0 else '运行中断，请查看上方错误。')
    except Exception as exc:events.put(str(exc))
    finally:proc=None;events.put('END')
def start():
    name,sheet,col,row,url,email=[v.get().strip() for v in fields]
    try:
        if not url.startswith('https://') or not all(re.fullmatch(r'[\w.+-]+@qq\.com',item,re.I) for item in re.split(r'[\s,，;；]+',email)):raise ValueError('请填写 HTTPS 搜索网址及 QQ 邮箱；多个邮箱用逗号分隔。')
        idx=int(col) if col.isdigit() else column_index_from_string(col.upper())
        book=load_workbook(name,read_only=True,data_only=True)
        try:
            ws=book[sheet]
            if not 1<=idx<=ws.max_column or not 1<=int(row)<=ws.max_row:raise ValueError('行号或列号超出范围')
            titles=list(dict.fromkeys(str(r[0]).strip() for r in ws.iter_rows(min_row=int(row),min_col=idx,max_col=idx,values_only=True) if r[0] and str(r[0]).strip()))
        finally:book.close()
        if not titles:raise ValueError('指定列没有题目')
    except Exception as exc:messagebox.showerror('检查设置',str(exc));return
    events.put(f'读取到 {len(titles)} 个不同题目，正在准备浏览器…')
    launch.config(state='disabled');threading.Thread(target=worker,args=(titles,url,email),daemon=True).start()
def resume():
    if proc and proc.poll() is None:proc.stdin.write('\n');proc.stdin.flush()
    confirm.config(state='disabled')
launch=ttk.Button(frame,text='开始检索',command=start);launch.grid(row=7,column=0,pady=10)
confirm=ttk.Button(frame,text='已登录，并同意平台求助条款，继续',command=resume,state='disabled');confirm.grid(row=7,column=1)
frame.rowconfigure(8,weight=1)
log_frame=ttk.Frame(frame)
log_frame.grid(row=8,columnspan=3,sticky='nsew')
log_frame.columnconfigure(0,weight=1)
log_frame.rowconfigure(0,weight=1)
log=tk.Text(log_frame,height=12,width=76,wrap='word')
scrollbar=ttk.Scrollbar(log_frame,orient='vertical',command=log.yview)
log.configure(yscrollcommand=scrollbar.set)
log.grid(row=0,column=0,sticky='nsew')
scrollbar.grid(row=0,column=1,sticky='ns')
def tick():
    follow_tail=log.yview()[1]>=0.999
    while not events.empty():
        msg=events.get()
        if msg=='END':launch.config(state='normal');confirm.config(state='disabled');continue
        if msg=='WAIT_LOGIN':confirm.config(state='normal');msg='请在 Edge 中登录并进入搜索页，然后回此窗口点击继续。'
        log.insert('end',msg+'\n')
        if follow_tail:log.see('end')
    root.after(120,tick)
def close():
    if proc and proc.poll() is None:proc.terminate()
    root.destroy()
root.protocol('WM_DELETE_WINDOW',close)
tick();root.mainloop()
