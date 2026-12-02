"""Silent SZCU campus portal login with Windows DPAPI credential storage."""
from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import wintypes
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.request
from urllib.parse import urlparse, parse_qs

from runtime_paths import APP_ROOT, powershell_environment
ROOT = APP_ROOT
DATA = Path(os.environ.get('LOCALAPPDATA', str(ROOT))) / 'SZCUCampusNet'
CONFIG = DATA / 'account.json'
LOG_DIR = ROOT / 'logs'
PORTAL = 'http://172.16.8.22/'
OPERATORS = ('中国联通', '中国移动', '中国电信', '校园网')
CAMPUS_WIFI = 'SZCU-331'
LOG = logging.getLogger('campus_net')
SUCCESS_EXIT = None  # Installed only by the entry point owning a Windows job.
RESULT_REPORTED = False


def report_result(code):
    global RESULT_REPORTED
    from connection_results import LABELS
    LOG.info('[RESULT:%s] %s', code, LABELS[code])
    RESULT_REPORTED = True


def finish_connection(message: str, code='SUBMITTED_ONLINE') -> str:
    report_result(code)
    if SUCCESS_EXIT is not None:
        SUCCESS_EXIT(message)
    return message


class LoginError(Exception):
    pass


def connect_wifi() -> None:
    """Request association using Windows' saved campus profile, without a shell."""
    target = read_account().get('wifi', CAMPUS_WIFI)
    LOG.info('正在自动连接目标 Wi-Fi：%s。', target)
    try:
        state = subprocess.run(['netsh.exe', 'wlan', 'show', 'interfaces'], capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW, timeout=2)
        output = state.stdout.decode('mbcs', errors='replace')
        if state.returncode == 0 and re.search(r'^\s*SSID\s*:\s*' + re.escape(target) + r'\s*$', output, re.MULTILINE):
            LOG.info('已连接目标校园 Wi-Fi，直接进行认证。')
            return
        result = subprocess.run(['netsh.exe', 'wlan', 'connect', f'name={target}',
                                 f'ssid={target}'], capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=2)
    except subprocess.TimeoutExpired:
        raise LoginError('连接校园 Wi-Fi 请求超时，请确认无线网卡已开启。') from None
    if result.returncode:
        raise LoginError(f'无法连接 {target}。请确认网络在范围内；首次连接有密码的 Wi-Fi，需先在 Windows 中连接并保存。')
    LOG.info('已向 Windows 提交 Wi-Fi 连接请求，接下来直接打开认证页。')


class Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def protect(value: str, decrypt: bool = False) -> str:
    """DPAPI CurrentUser: encrypted data can only be read by this Windows user."""
    raw = base64.b64decode(value) if decrypt else value.encode('utf-8')
    buffer = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    result = Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if decrypt:
        ok = crypt.CryptUnprotectData(ctypes.byref(source), None, None, None,
                                     None, 1, ctypes.byref(result))
    else:
        ok = crypt.CryptProtectData(ctypes.byref(source), 'Campus account', None,
                                   None, None, 1, ctypes.byref(result))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        output = ctypes.string_at(result.data, result.size)
        return output.decode('utf-8') if decrypt else base64.b64encode(output).decode('ascii')
    finally:
        kernel.LocalFree(ctypes.cast(result.data, ctypes.c_void_p))


def save_account(username: str, password: str, operator: str, wifi: str = CAMPUS_WIFI, wait_seconds: int = 15) -> None:
    if not username.strip() or not password or operator not in OPERATORS:
        raise LoginError('请填写学工号、密码和运营商。')
    if not wifi or len(wifi.encode('utf-8')) > 32 or any(char in wifi for char in '\x00\r\n'):
        raise LoginError('请选择有效的目标 Wi-Fi。')
    DATA.mkdir(parents=True, exist_ok=True)
    if type(wait_seconds) is not int or not 5 <= wait_seconds <= 60:
        raise LoginError('等待上限需要是 5 至 60 秒的整数。')
    value = protect(json.dumps({'username': username.strip(), 'password': password,
                                'operator': operator, 'wifi': wifi, 'wait_seconds': wait_seconds}, ensure_ascii=False))
    temp = CONFIG.with_suffix('.tmp')
    temp.write_text(json.dumps({'version': 1, 'encrypted_account': value}), encoding='utf-8')
    temp.replace(CONFIG)


def read_account() -> dict:
    if not CONFIG.exists():
        raise LoginError('尚未配置账号，请打开配置校园网.lnk。')
    try:
        account = json.loads(protect(json.loads(CONFIG.read_text(encoding='utf-8'))
                                     ['encrypted_account'], decrypt=True))
        if not account['username'] or not account['password'] or account['operator'] not in OPERATORS:
            raise ValueError('invalid account')
        account.setdefault('wifi', CAMPUS_WIFI)
        account.setdefault('wait_seconds', 15)
        return account
    except Exception:
        raise LoginError('账号配置无法读取，请使用当前 Windows 用户重新配置。') from None


def online(timeout: float = 2, request_context=None) -> bool:
    """One bounded check: one ICMP request per host, stop at the first reply."""
    deadline = time.monotonic() + timeout
    for host in ('baidu.com', 'bilibili.com'):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        started = time.monotonic()
        LOG.info('一次性联网检查：发送 ping %s。', host)
        try:
            result = subprocess.run(['ping.exe', '-4', '-n', '1', '-w', '700', host],
                                    capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
                                    timeout=min(1.1, remaining))
            # Windows can return exit code zero for an unreachable response.
            # A TTL field identifies an actual IPv4 echo reply.
            if result.returncode == 0 and b'ttl=' in result.stdout.lower():
                LOG.info('ping %s 收到回复，联网检查通过。', host)
                return True
            LOG.info('ping %s 未收到有效回复，退出码=%s，耗时=%.2f 秒。', host, result.returncode, time.monotonic() - started)
        except (subprocess.TimeoutExpired, OSError) as error:
            LOG.info('ping %s 未完成（%s），耗时=%.2f 秒。', host, type(error).__name__, time.monotonic() - started)
    LOG.info('一次性 ping 检查未收到回复。')
    return False


def portal_already_logged_in(page) -> bool:
    try:
        if not trusted_page(page.url):
            return False
        # The real successful page is titled 注销页 and contains no literal
        # 已登录 text in its visible body.
        title = page.title()
        if isinstance(title, str) and title.strip() == '注销页':
            return True
        text = page.locator('body').inner_text(timeout=300)
        return any(term in text for term in ('已经登录', '已登录', '登录成功', '认证成功'))
    except Exception:
        return False


def trusted_page(url: str) -> bool:
    parsed = urlparse(url)
    return parsed.scheme in ('http', 'https') and parsed.hostname == '172.16.8.22'


def operator_match(label: str, operator: str) -> bool:
    # Portal labels may use 联通/中国联通/联通用户, but never select a default option.
    if operator == '校园网':
        return '校园网' in label or '校园内网' in label
    return operator in label or operator.removeprefix('中国') in label


def visible_one(page, selectors: tuple[str, ...]):
    for selector in selectors:
        candidates = page.locator(selector)
        for index in range(candidates.count()):
            candidate = candidates.nth(index)
            if candidate.is_visible() and candidate.is_enabled():
                return candidate
    return None


def fill_login(page, account: dict) -> None:
    if not trusted_page(page.url):
        raise LoginError('页面跳转到了其他地址，已停止填写账号。')
    # Dr.COM renders the inputs before its external JavaScript finishes.
    # Clicking earlier can submit a plain form without the carrier suffix.
    forms = page.locator('form[name="f1"]')
    if forms.count() and re.search(r'\bee\s*\(', forms.first.get_attribute('onsubmit') or ''):
        page.wait_for_function(
            "typeof window.ee === 'function' && window.login && "
            "typeof window.login.init === 'function'", timeout=1500)
    captcha = visible_one(page, ('input[name="captcha"]', 'input[placeholder*="验证码"]'))
    if captcha is not None:
        raise LoginError('认证页要求验证码，请在校园认证页手动登录。未自动提交账号。')
    username = visible_one(page, ('input[placeholder*="学工号"]',
                                 'input[placeholder*="账号"]',
                                 'input[name="DDDDD"]', 'input#username',
                                 'input[name="username"]'))
    password = visible_one(page, ('input[placeholder*="密码"]', 'input[type="password"]'))
    button = visible_one(page, ('button:has-text("登录")', 'input[value="登录"]',
                               'a:has-text("登录")', 'input[name="0MKKey"]'))
    if username is None or password is None or button is None:
        raise LoginError('未识别到完整登录表单，未提交账号。')
    matched = False
    selects = page.locator('select')
    for index in range(selects.count()):
        select = selects.nth(index)
        if not select.is_visible():
            continue
        options = select.locator('option')
        for option_index in range(options.count()):
            option = options.nth(option_index)
            label = option.inner_text().strip()
            if operator_match(label, account['operator']):
                if option.get_attribute('disabled') is not None:
                    continue
                select.select_option(index=option_index)
                matched = True
                break
        if matched:
            break
    if not matched:
        raise LoginError('未找到“中国联通”等对应运营商选项，未提交账号。')
    # Install the guard before typing, including input-event requests and redirects.
    def guard(route):
        if trusted_page(route.request.url):
            route.continue_()
        else:
            route.abort()
    page.context.route('**/*', guard)
    username.fill(account['username'])
    password.fill(account['password'])
    if username.input_value() != account['username'] or password.input_value() != account['password']:
        raise LoginError('表单填写后内容核验失败，未点击登录。')
    if not trusted_page(page.url):
        raise LoginError('认证页地址变化，已停止登录。')
    LOG.info('已选择运营商并填写账号密码，表单值核验通过。')
    button.click(timeout=1000, no_wait_after=True)
    LOG.info('已点击登录按钮。')


def record_authentication(page) -> dict:
    attempt = {'sent': False, 'status': None, 'result': None, 'failure': None}
    requests = []

    def requested(request):
        if not trusted_page(request.url):
            return
        parsed = urlparse(request.url)
        query = parse_qs(parsed.query)
        is_login_action = (parsed.path.rstrip('/').endswith('/login')
                           or query.get('a') == ['login'])
        # The live Dr.COM page submits GET JSONP despite its POST form markup.
        is_form_post = request.method == 'POST' and request.resource_type in ('document', 'xhr', 'fetch')
        if is_login_action or is_form_post:
            attempt['sent'] = True
            requests.append(request)
            LOG.info('已观察到校园认证请求：%s（%s）。', request.method, request.resource_type)

    def responded(response):
        if response.request in requests:
            attempt['status'] = response.status
            attempt['_response'] = response
            LOG.info('校园认证服务器响应：HTTP %s。', response.status)

    def failed(request):
        if request in requests:
            attempt['failure'] = '认证请求传输失败'
            LOG.warning('已提交认证请求，但传输失败。')

    page.on('request', requested)
    page.on('response', responded)
    page.on('requestfailed', failed)
    return attempt


def update_authentication(attempt):
    response = attempt.get('_response')
    if response is None or attempt.get('_parsed'):
        return
    try:
        # Read the body outside browser event callbacks so synchronous
        # Playwright can finish dispatching network events first.
        raw = response.body()
        try:
            body = raw.decode('utf-8')
        except UnicodeDecodeError:
            body = raw.decode('gb18030')
        start, end = body.find('{'), body.rfind('}')
        value = json.loads(body[start:end + 1])
        result = value.get('result')
        attempt['_parsed'] = True
        if result in (1, '1', 'ok'):
            attempt['result'] = True
            LOG.info('认证服务器返回：登录成功。')
        elif result in (0, '0', 'fail'):
            message = str(value.get('msg', ''))
            if str(value.get('ret_code')) == '2':
                try:
                    raw_message = base64.b64decode(message, validate=True)
                    try:
                        message = raw_message.decode('utf-8')
                    except UnicodeDecodeError:
                        message = raw_message.decode('gb18030')
                except Exception:
                    pass
            normalized = re.sub(r'\s+', '', message.lower())
            if 'ip' in normalized and any(term in normalized for term in ('已在线', '已经在线', '已登录', 'alreadyonline', 'hasbeenonline')):
                attempt['result'] = None
                LOG.info('服务器提示当前 IP 已在线，继续确认网络。')
                return
            attempt['result'] = False
            LOG.warning('认证服务器返回：登录失败。')
    except Exception:
        pass


def connect(wait_seconds: int = 5) -> str:
    deadline = time.monotonic() + wait_seconds
    account = read_account()
    try:
        from playwright.sync_api import sync_playwright, TimeoutError as BrowserTimeout
    except ImportError:
        raise LoginError('缺少浏览器组件，请先运行“安装.bat”。') from None
    with sync_playwright() as playwright:
        try:
            LOG.info('启动 Microsoft Edge：headless=True，无窗口认证模式。')
            browser = playwright.chromium.launch(channel='msedge', headless=True,
                                                  args=['--no-proxy-server'],
                                                  timeout=max(1, int((deadline - time.monotonic()) * 1000)))
        except Exception:
            raise LoginError('无法启动 Microsoft Edge，请确认 Edge 已安装。') from None
        try:
            context = browser.new_context(service_workers='block')
            page = context.new_page()
            page.set_default_timeout(1000)
            page.on('dialog', lambda dialog: dialog.dismiss())
            reported_wait = False
            already_authenticated = False
            while True:
                try:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        report_result('PAGE_TIMEOUT')
                        raise LoginError('快速登录时间预算已用完，程序退出。')
                    page.goto(PORTAL, wait_until='domcontentloaded', timeout=max(1, min(1500, int(remaining * 1000))))
                    if not trusted_page(page.url):
                        raise LoginError('认证页地址与配置不符，已停止登录。')
                    page.locator('input[type="password"], input[placeholder*="密码"]').first.wait_for(
                        state='visible', timeout=300)
                    break
                except LoginError:
                    raise
                except Exception as error:
                    if portal_already_logged_in(page):
                        already_authenticated = True
                        break
                    if not reported_wait:
                        code = re.search(r'net::(ERR_[A-Z_]+)', str(error))
                        detail = code.group(1) if code else type(error).__name__
                        LOG.info('认证页暂未就绪（%s），等待网络；VPN 可能影响校内地址访问。', detail)
                        reported_wait = True
                    if time.monotonic() >= deadline:
                        if online(timeout=2):
                            return finish_connection('认证页不可访问，但 ping联网检查通过。', 'ALREADY_ONLINE')
                        report_result('PAGE_TIMEOUT')
                        raise LoginError('认证页不可访问，一次性 ping 检查未收到回复。') from None
                    time.sleep(min(0.1, max(0, deadline - time.monotonic())))
            attempt = record_authentication(page)
            if already_authenticated:
                LOG.info('认证页显示已登录，继续检查实际网络可用性。')
            else:
                LOG.info('认证页就绪，开始一次登录。')
                try:
                    fill_login(page, account)
                except BrowserTimeout:
                    raise LoginError('后台填写或点击登录超时。') from None
            # Dispatch the click/request events once; the portal may become
            # unreachable after the gateway grants Internet access.
            if not already_authenticated:
                page.wait_for_timeout(200)
            if online(timeout=2):
                code = 'SUBMITTED_ONLINE' if not already_authenticated and attempt['sent'] else 'ALREADY_ONLINE'
                return finish_connection('登录操作已结束，ping联网检查通过。', code)
            report_result('SUBMITTED_OFFLINE' if attempt['sent'] else 'NOT_SUBMITTED_OFFLINE')
            raise LoginError('本次登录操作已结束，但一次性 ping 检查未收到回复。')
        finally:
            browser.close()


def set_startup(enabled: bool) -> None:
    command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
               '-File', str(ROOT / 'startup.ps1'), '-Mode', 'enable' if enabled else 'disable',
               '-Python', str(Path(sys.executable).with_name('pythonw.exe')), '-Script', str(ROOT / 'bootstrap.pyw')]
    if getattr(sys, 'frozen', False):
        command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                   '-File', str(ROOT / 'startup.ps1'), '-Mode', 'enable' if enabled else 'disable',
                   '-AppExe', sys.executable]
    if enabled:
        account = read_account()
        command.extend(['-Wifi', account.get('wifi', CAMPUS_WIFI), '-WaitSeconds', str(account.get('wait_seconds', 15))])
    result = subprocess.run(command, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
                            env=powershell_environment())
    if result.returncode:
        raise LoginError('自启动计划任务配置失败，请检查任务注册权限。')


def main() -> int:
    global RESULT_REPORTED
    RESULT_REPORTED = False
    DATA.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(LOG_DIR / 'campus.log', maxBytes=200_000, backupCount=2, encoding='utf-8')
    formatter = logging.Formatter('%(asctime)s PID=%(process)d %(levelname)s %(message)s')
    handler.setFormatter(formatter)
    LOG.addHandler(handler)
    run_id = os.environ.get('SZCU_TEST_ID', '')
    if re.fullmatch(r'[A-Za-z0-9_-]{1,80}', run_id):
        directory = LOG_DIR / 'runs'
        directory.mkdir(parents=True, exist_ok=True)
        run_handler = logging.FileHandler(directory / f'{run_id}.log', encoding='utf-8')
        run_handler.setFormatter(formatter)
        LOG.addHandler(run_handler)
    LOG.setLevel(logging.INFO)
    parser = argparse.ArgumentParser(description='校园网自动认证')
    startup_options = parser.add_mutually_exclusive_group()
    startup_options.add_argument('--enable-startup', action='store_true')
    startup_options.add_argument('--disable-startup', action='store_true')
    parser.add_argument('--wait-seconds', type=int, default=None)
    args = parser.parse_args()
    if args.enable_startup or args.disable_startup:
        try:
            if args.enable_startup:
                read_account()
            set_startup(args.enable_startup)
            LOG.info('已启用静默自启动。' if args.enable_startup else '已关闭自启动。')
            return 0
        except LoginError as error:
            LOG.warning(str(error))
            return 1
    # Prevent concurrent startup/manual instances from submitting duplicate logins.
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    mutex = kernel.CreateMutexW(None, False, 'Local\\SZCUCampusNetLogin')
    if not mutex:
        LOG.warning('无法创建登录互斥锁，未进行认证。')
        return 1
    if ctypes.get_last_error() == 183:
        report_result('BUSY')
        LOG.info('已有后台认证进程，本次退出。')
        kernel.CloseHandle(mutex)
        return 0
    try:
        LOG.info('后台认证进程启动；测试编号=%s；模式=一次性连接、认证、ping 检测。', run_id or 'Windows启动')
        connect_wifi()
        wait_seconds = args.wait_seconds if args.wait_seconds is not None else read_account().get('wait_seconds', 15)
        LOG.info('认证就绪等待上限=%s 秒；就绪即执行。', wait_seconds)
        LOG.info(connect(wait_seconds=max(0, wait_seconds)))
        return 0
    except LoginError as error:
        if not RESULT_REPORTED:
            report_result('NOT_SUBMITTED')
        LOG.warning(str(error))
        return 1
    except Exception as error:
        if not RESULT_REPORTED:
            report_result('NOT_SUBMITTED')
        LOG.error('后台认证出现异常（%s）。', type(error).__name__)
        return 1
    finally:
        kernel.CloseHandle(mutex)
        LOG.info('后台认证进程结束，浏览器资源已释放。')


if __name__ == '__main__':
    raise SystemExit(main())
