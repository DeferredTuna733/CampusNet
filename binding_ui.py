"""Manual binding dialog; all network operations run off the Tk thread."""
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from operator_binding import BindingSession, OPERATORS, ServiceError, CaptchaRequired

class BindingWindow:
    def __init__(self, parent, account='', password=''):
        self.root = tk.Toplevel(parent)
        self.root.title('绑定运营商账号')
        self.root.geometry('720x520')
        self.root.transient(parent)
        self.events = queue.Queue()
        self.session = BindingSession()
        self.loaded = False
        self.closed = False
        self.account = tk.StringVar(value=account)
        self.password = tk.StringVar(value=password)
        self.accounts = [tk.StringVar() for _ in OPERATORS]
        self.passwords = [tk.StringVar() for _ in OPERATORS]
        self.status = tk.StringVar(value='使用校园账号登录并读取当前绑定。')
        frame = ttk.Frame(self.root, padding=20)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(1, weight=1)
        frame.columnconfigure(2, weight=1)
        ttk.Label(frame, text='自助服务账号').grid(row=0, column=0, pady=8)
        ttk.Entry(frame, textvariable=self.account).grid(row=0, column=1, sticky='ew')
        ttk.Entry(frame, textvariable=self.password, show='●').grid(row=0, column=2, sticky='ew', padx=8)
        self.load_button = ttk.Button(frame, text='登录并读取绑定', command=self.load)
        self.load_button.grid(row=1, column=1, pady=8)
        self.code = tk.StringVar()
        captcha_row = ttk.Frame(frame)
        captcha_row.grid(row=1, column=2, sticky='ew')
        self.captcha_label = ttk.Label(captcha_row, text='登录需要验证码')
        self.captcha_label.pack(side='left')
        ttk.Entry(captcha_row, textvariable=self.code, width=8).pack(side='left', padx=8)
        self.captcha_image = None
        ttk.Label(frame, text='运营商账号').grid(row=2, column=1)
        ttk.Label(frame, text='运营商密码（不保存）').grid(row=2, column=2)
        self.entries = []
        for i, operator in enumerate(OPERATORS):
            ttk.Label(frame, text=operator).grid(row=i+3, column=0, pady=10)
            for col, variable in ((1,self.accounts[i]),(2,self.passwords[i])):
                entry = ttk.Entry(frame, textvariable=variable, show='●' if col == 2 else '', state='disabled')
                entry.grid(row=i+3, column=col, sticky='ew', padx=8)
                self.entries.append(entry)
        ttk.Label(frame, text='与网页一样统一提交三行。未修改的账号请保留；\n密码留空沿用网页的处理规则，提交前请核对。本工具不提供解绑。', wraplength=630).grid(row=6,column=0,columnspan=3,sticky='w',pady=12)
        self.submit_button = ttk.Button(frame, text='提交绑定', command=self.submit, state='disabled')
        self.submit_button.grid(row=7,column=1,pady=8)
        ttk.Label(frame, textvariable=self.status, wraplength=630).grid(row=8,column=0,columnspan=3,sticky='w')
        self.root.protocol('WM_DELETE_WINDOW', self.close)
        self.root.after(100,self.drain)
    def close(self):
        self.closed = True
        self.password.set('')
        for variable in self.passwords: variable.set('')
        self.root.destroy()
    def run(self, action):
        self.load_button.configure(state='disabled')
        self.submit_button.configure(state='disabled')
        for entry in self.entries: entry.configure(state='disabled')
        def work():
            try: self.events.put(('ok',action()))
            except CaptchaRequired as error: self.events.put(('captcha',error.image))
            except ServiceError as error: self.events.put(('error',str(error)))
            except Exception: self.events.put(('error','操作未完成，请重新读取绑定后在网页核对。'))
        threading.Thread(target=work,daemon=True).start()
    def load(self):
        account,password = self.account.get().strip(),self.password.get()
        if not account or not password:
            self.status.set('请填写校园账号及密码。'); return
        self.loaded=False
        self.status.set('正在登录并读取…')
        code = self.code.get().strip()
        self.code.set('')
        self.run(lambda:self.session.login(account,password,code))
    def submit(self):
        accounts=tuple(v.get().strip() for v in self.accounts)
        passwords=tuple(v.get() for v in self.passwords)
        if not messagebox.askokcancel('确认提交','将向学校提交当前三行绑定信息。请确认账号和密码正确。',parent=self.root): return
        self.status.set('正在提交并读取账号结果…')
        self.run(lambda:self.session.submit(accounts,passwords))
    def drain(self):
        if self.closed:return
        try:
            kind,result=self.events.get_nowait()
            self.load_button.configure(state='normal')
            for variable in self.passwords:variable.set('')
            if kind=='captcha':
                self.captcha_image = tk.PhotoImage(data=result)
                self.captcha_label.configure(image=self.captcha_image, text='')
                self.loaded=False
                self.status.set('请输入图片验证码，再点击登录并读取绑定。')
            elif kind=='ok':
                for variable,value in zip(self.accounts,result):variable.set(value)
                self.loaded=True
                self.status.set('已读取当前绑定账号。密码是否有效以学校实际认证结果为准。')
            else:
                self.loaded=False
                self.status.set(result + ' 可修改上方校园账号密码后重新读取。')
            self.submit_button.configure(state='normal' if self.loaded else 'disabled')
            for entry in self.entries:entry.configure(state='normal' if self.loaded else 'disabled')
        except queue.Empty:pass
        self.root.after(100,self.drain)
