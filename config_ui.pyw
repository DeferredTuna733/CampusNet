"""Manual configuration and testing UI; never used by the startup task."""
from pathlib import Path
from datetime import datetime
import os
import queue
import re
import site
import subprocess
import sys
import threading
import uuid
import tkinter as tk
from tkinter import ttk

from runtime_paths import APP_ROOT, powershell_environment
ROOT = APP_ROOT
site.addsitedir(str(ROOT / '.venv' / 'Lib' / 'site-packages'))
import campus_net
from connection_results import describe


def scan_wifi():
    result = subprocess.run(['netsh.exe', 'wlan', 'show', 'networks', 'mode=bssid'],
                            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW, timeout=10)
    output = result.stdout.decode('mbcs', errors='replace')
    if result.returncode:
        raise RuntimeError('无法扫描 Wi-Fi。请开启无线网卡，并在 Windows 设置中允许位置访问。')
    names = re.findall(r'^[ \t]*SSID[ \t]+\d+[ \t]*:[ \t]*([^\r\n]*?)[ \t]*\r?$', output, re.MULTILINE)
    return list(dict.fromkeys(name for name in names if name))


def windowless_python():
    if getattr(sys, 'frozen', False):
        return sys.executable
    # Prefer the installed interpreter over the virtual environment redirector.
    config = ROOT / '.venv' / 'pyvenv.cfg'
    for line in config.read_text(encoding='utf-8').splitlines():
        if line.startswith('home ='):
            return str(Path(line.split('=', 1)[1].strip()) / 'pythonw.exe')
    raise RuntimeError('找不到 Python，请重新运行安装程序。')


class ConfigWindow:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.process = None
        self.busy = False
        self.closed = False
        self.test_lines = []
        self.startup_known = None
        self.startup_wifi_known = campus_net.CAMPUS_WIFI
        self.startup_wait_known = 15
        self.wait_seconds = tk.IntVar(value=15)
        self.wifi = tk.StringVar(value=campus_net.CAMPUS_WIFI)
        self.scanning = False
        self.username = tk.StringVar()
        self.password = tk.StringVar()
        self.operator = tk.StringVar(value='中国联通')
        self.startup = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value='正在读取配置…')
        root.title('校园网 · 配置与测试')
        root.geometry('840x740')
        root.minsize(780, 650)
        style = ttk.Style(root)
        style.theme_use('vista')
        style.configure('TLabel', font=('Microsoft YaHei UI', 10))
        style.configure('TButton', font=('Microsoft YaHei UI', 10), padding=(12, 7))
        frame = ttk.Frame(root, padding=24)
        frame.pack(fill='both', expand=True)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(11, weight=1)
        ttk.Label(frame, text='校园网配置', font=('Microsoft YaHei UI', 18, 'bold')).grid(row=0, column=0, columnspan=2, sticky='w')
        ttk.Label(frame, text='保存账号后即可测试，无需重启电脑。').grid(row=1, column=0, columnspan=2, sticky='w', pady=(6, 18))
        for row, label, variable in ((2, '学工号', self.username), (3, '密码', self.password)):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky='w', padx=(0, 18), pady=7)
            ttk.Entry(frame, textvariable=variable, show='●' if row == 3 else '').grid(row=row, column=1, sticky='ew', pady=7, ipady=4)
        ttk.Label(frame, text='运营商').grid(row=4, column=0, sticky='w', pady=7)
        ttk.Combobox(frame, textvariable=self.operator, values=campus_net.OPERATORS, state='readonly').grid(row=4, column=1, sticky='ew', pady=7, ipady=4)
        ttk.Label(frame, text='目标 Wi-Fi').grid(row=5, column=0, sticky='w', pady=7)
        wifi_frame = ttk.Frame(frame)
        wifi_frame.grid(row=5, column=1, sticky='ew', pady=7)
        wifi_frame.columnconfigure(0, weight=1)
        self.wifi_list = ttk.Combobox(wifi_frame, textvariable=self.wifi, values=(campus_net.CAMPUS_WIFI,), state='readonly')
        self.wifi_list.grid(row=0, column=0, sticky='ew', ipady=4)
        self.scan_button = ttk.Button(wifi_frame, text='扫描 Wi-Fi', command=self.scan)
        self.scan_button.grid(row=0, column=1, padx=(10, 0))
        ttk.Label(frame, text='认证等待上限（秒）').grid(row=6, column=0, sticky='w', pady=7)
        wait_frame = ttk.Frame(frame)
        wait_frame.grid(row=6, column=1, sticky='ew', pady=7)
        ttk.Spinbox(wait_frame, from_=5, to=60, textvariable=self.wait_seconds, width=6).pack(side='left')
        ttk.Label(wait_frame, text='5–60 秒；就绪后立即登录，不会等满上限。', foreground='#666666').pack(side='left', padx=10)
        ttk.Checkbutton(frame, text='登录 Windows 后自动联网（后台静默）', variable=self.startup).grid(row=7, column=0, columnspan=2, sticky='w', pady=(12, 8))
        actions = ttk.Frame(frame)
        actions.grid(row=8, column=0, columnspan=2, sticky='ew', pady=8)
        self.save_button = ttk.Button(actions, text='保存配置', command=self.save)
        self.save_button.pack(side='left')
        self.test_button = ttk.Button(actions, text='保存并立即测试联网', command=self.test)
        self.test_button.pack(side='left', padx=10)
        self.http_button = ttk.Button(actions, text='实验：HTTP 登录', command=lambda: self.begin(True, True))
        self.http_button.pack(side='left', padx=(0, 10))
        ttk.Button(actions, text='打开认证页', command=lambda: os.startfile(campus_net.PORTAL)).pack(side='left')
        services = ttk.Frame(frame)
        services.grid(row=9, column=0, columnspan=2, sticky='ew', pady=(6, 12))
        services.columnconfigure(0, weight=1)
        ttk.Button(services, text='绑定运营商账号', command=self.open_binding).grid(row=0, column=1, sticky='e', padx=(12, 0))
        ttk.Label(services, text='程序自动连接所选 Wi-Fi，再进行校园网认证。\n首次使用有密码的 Wi-Fi，需先在 Windows 中连接并保存。', foreground='#666666').grid(row=0, column=0, sticky='w')
        ttk.Label(frame, textvariable=self.status, wraplength=600).grid(row=10, column=0, columnspan=2, sticky='w', pady=(0, 8))
        logframe = ttk.Frame(frame)
        logframe.grid(row=11, column=0, columnspan=2, sticky='nsew')
        self.log = tk.Text(logframe, height=10, wrap='word', font=('Microsoft YaHei UI', 9), relief='solid', borderwidth=1, state='disabled')
        scroll = ttk.Scrollbar(logframe, orient='vertical', command=self.log.yview)
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(side='left', fill='both', expand=True)
        scroll.pack(side='right', fill='y')
        ttk.Label(frame, text='密码使用 Windows 加密保存。详细日志保存在项目 logs 文件夹。', foreground='#666666', font=('Microsoft YaHei UI', 9)).grid(row=12, column=0, columnspan=2, sticky='w', pady=(12, 0))
        try:
            account = campus_net.read_account()
            self.username.set(account['username'])
            self.password.set(account['password'])
            self.operator.set(account['operator'])
            self.wifi.set(account.get('wifi', campus_net.CAMPUS_WIFI))
            self.wifi_list.configure(values=(self.wifi.get(),))
            self.startup_wifi_known = self.wifi.get()
            self.wait_seconds.set(account.get('wait_seconds', 15))
            self.startup_wait_known = self.wait_seconds.get()
        except campus_net.LoginError:
            pass
        self.set_busy(True)
        threading.Thread(target=self.read_startup, daemon=True).start()
        root.after(100, self.drain)
        root.protocol('WM_DELETE_WINDOW', self.close)

    def open_binding(self):
        from binding_ui import BindingWindow
        BindingWindow(self.root, self.username.get(), self.password.get())

    def set_busy(self, value):
        self.busy = value
        state = 'disabled' if value else 'normal'
        self.save_button.configure(state=state)
        self.test_button.configure(state=state)
        self.http_button.configure(state=state)

    def append(self, text):
        self.log.configure(state='normal')
        self.log.insert('end', text + '\n')
        self.log.see('end')
        self.log.configure(state='disabled')

    def scan(self):
        if self.scanning:
            return
        self.scanning = True
        self.scan_button.configure(state='disabled')
        self.status.set('正在扫描附近的 Wi-Fi…')

        def worker():
            try:
                self.events.put(('networks', scan_wifi()))
            except Exception as error:
                message = str(error) if isinstance(error, RuntimeError) else '扫描超时，请确认 Wi-Fi 开启后重试。'
                self.events.put(('scan_error', message))

        threading.Thread(target=worker, daemon=True).start()

    def read_startup(self):
        command = ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                   "$ErrorActionPreference='Stop'; Import-Module ($PSHOME+'\\Modules\\ScheduledTasks\\ScheduledTasks.psd1') -Force; $t=Get-ScheduledTask -TaskName SZCUCampusNet -ErrorAction SilentlyContinue; if ($t -and $t.State -ne 'Disabled') { 'enabled' } else { 'disabled' }"]
        try:
            result = subprocess.run(command, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
                                    timeout=10, env=powershell_environment())
            value = result.stdout.decode(errors='replace').strip()
            if result.returncode or value not in ('enabled', 'disabled'):
                raise RuntimeError()
            self.events.put(('startup', value == 'enabled'))
        except Exception:
            self.events.put(('startup', None))

    def settings(self):
        username, password, operator = self.username.get().strip(), self.password.get(), self.operator.get()
        if not username or not password:
            self.status.set('请填写学工号和密码。')
            return None
        if not self.wifi.get():
            self.status.set('请先扫描并选择目标 Wi-Fi。')
            return None
        try:
            wait_seconds = self.wait_seconds.get()
            if not 5 <= wait_seconds <= 60:
                raise ValueError()
        except (ValueError, tk.TclError):
            self.status.set('等待上限需要是 5 至 60 秒的整数。')
            return None
        return username, password, operator, self.startup.get(), self.wifi.get(), wait_seconds

    def save(self):
        self.begin(False)

    def test(self):
        self.begin(True)

    def begin(self, test, http_experiment=False):
        if self.busy:
            return
        settings = self.settings()
        if settings is None:
            return
        self.set_busy(True)
        if test:
            self.log.configure(state='normal')
            self.log.delete('1.0', 'end')
            self.log.configure(state='disabled')
        self.status.set('正在保存并启动测试…' if test else '正在保存配置…')
        threading.Thread(target=self.work, args=(settings, test, http_experiment), daemon=True).start()

    def work(self, settings, test, http_experiment=False):
        try:
            username, password, operator, enabled, wifi, wait_seconds = settings
            campus_net.save_account(username, password, operator, wifi, wait_seconds)
            if enabled != self.startup_known or (enabled and (wifi != self.startup_wifi_known or wait_seconds != self.startup_wait_known)) or (getattr(sys, 'frozen', False) and enabled and not test):
                campus_net.set_startup(enabled)
            self.events.put(('saved', (enabled, wifi, wait_seconds)))
            if not test:
                self.events.put(('done', '配置已保存。'))
                return
            run_id = datetime.now().strftime('%Y%m%d-%H%M%S') + '-' + uuid.uuid4().hex[:6]
            log_directory = ROOT / 'logs' / 'runs'
            log_directory.mkdir(parents=True, exist_ok=True)
            logfile = log_directory / f'{run_id}.log'
            self.events.put(('log', f'测试编号：{run_id}；本次日志：{logfile}'))
            self.events.put(('log', '模式：HTTP 实验（开机流程不变）' if http_experiment else '模式：稳定版 Edge'))
            environment = os.environ.copy()
            environment['SZCU_TEST_ID'] = run_id
            self.test_lines = []
            offset = logfile.stat().st_size if logfile.exists() else 0
            command = [windowless_python(), str(ROOT / 'bootstrap.pyw')]
            if getattr(sys, 'frozen', False):
                command = [sys.executable, '--worker']
            if http_experiment:
                command.append('--http-experiment')
            process = subprocess.Popen(command, cwd=ROOT,
                                       creationflags=subprocess.CREATE_NO_WINDOW,
                                       env=environment,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.process = process
            if self.closed:
                process.terminate()
            self.events.put(('message', '正在后台填写认证页并测试联网…'))
            while process.poll() is None:
                threading.Event().wait(0.15)
                offset = self.read_log(logfile, offset)
            self.read_log(logfile, offset)
            entry_log = log_directory / f'{run_id}.startup.log'
            if entry_log.exists():
                self.events.put(('log', '—— 入口与退出记录 ——'))
                self.read_log(entry_log, 0)
            popup_log = log_directory / f'{run_id}.popup.log'
            if popup_log.exists():
                self.events.put(('log', '—— Windows 检测页处理记录 ——'))
                self.read_log(popup_log, 0)
            self.events.put(('log', f'本次后台进程退出码：{process.returncode}'))
            self.process = None
            self.events.put(('done', describe(self.test_lines, process.returncode)))
            if process.returncode != 0:
                self.events.put(('log', '若认证日志没有结束记录，程序已因超时自动清理。入口诊断见 logs/startup.log。'))
        except campus_net.LoginError as error:
            self.events.put(('done', str(error)))
        except Exception as error:
            self.events.put(('done', f'操作失败（{type(error).__name__}），请检查配置或安装。'))

    def read_log(self, path, offset):
        if path.exists():
            if path.stat().st_size < offset:
                offset = 0
            with path.open('rb') as stream:
                stream.seek(offset)
                for line in stream.read().decode('utf-8', errors='replace').splitlines():
                    self.test_lines.append(line)
                    self.events.put(('log', line))
                return stream.tell()
        return offset

    def drain(self):
        while not self.events.empty():
            kind, value = self.events.get_nowait()
            if kind == 'startup':
                self.startup_known = value
                if value is not None:
                    self.startup.set(value)
                self.status.set('已加载配置，可直接测试。' if value is not None else '未能读取自启动状态；保存时将应用勾选项。')
                self.set_busy(False)
                self.scan()
            elif kind in ('networks', 'scan_error'):
                self.scanning = False
                self.scan_button.configure(state='normal')
                if kind == 'networks':
                    choices = list(value)
                    # Keep the saved target even if it is temporarily out of range.
                    if self.wifi.get() and self.wifi.get() not in choices:
                        choices.append(self.wifi.get())
                    self.wifi_list.configure(values=choices)
                    self.status.set(f'发现 {len(value)} 个 Wi-Fi，请选择目标后保存。' if value else '未发现可用 Wi-Fi，已保留保存的目标。')
                else:
                    self.status.set(value)
            elif kind == 'saved':
                self.startup_known, self.startup_wifi_known, self.startup_wait_known = value
            elif kind == 'log':
                self.append(value)
            else:
                self.status.set(value)
                if kind == 'done':
                    self.set_busy(False)
        if not self.closed:
            self.root.after(100, self.drain)

    def close(self):
        self.closed = True
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()  # Its Windows job cleans up its own descendants.
        self.root.destroy()


if __name__ == '__main__':
    from config_instance import ConfigInstance, watch_activation
    instance = ConfigInstance()
    try:
        if not instance.primary:
            instance.activate_existing()
        else:
            window = tk.Tk()
            ConfigWindow(window)
            watch_activation(window, instance)
            window.mainloop()
    finally:
        instance.close()
