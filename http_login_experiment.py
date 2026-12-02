"""Opt-in HTTP experiment. Never used by the regular startup task."""
from html.parser import HTMLParser
from http.cookiejar import CookieJar
import ipaddress
import re
import secrets
import time
import urllib.request
from urllib.parse import urlencode, urlsplit

import campus_net as app


class PortalNotReady(app.LoginError):
    pass


class PortalFields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.options = []
        self.option = None
        self.captcha = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'option':
            self.option = [attrs.get('value', ''), '']
        if tag == 'input' and attrs.get('type', '').lower() != 'hidden':
            if any(part in attrs.get('name', '').lower() for part in ('captcha', 'checkcode', 'verifycode')):
                self.captcha = True

    def handle_data(self, text):
        if self.option is not None:
            self.option[1] += text

    def handle_endtag(self, tag):
        if tag == 'option' and self.option is not None:
            self.options.append(self.option)
            self.option = None


def variable(document, name):
    match = re.search(r'\b' + re.escape(name) + r'\s*=\s*([\'"])([^\'"\r\n]*)\1', document)
    return match.group(2).strip() if match else ''


def build_request(document, account):
    address = variable(document, 'v46ip') or variable(document, 'ss5')
    try:
        ip = ipaddress.ip_address(address)
        if ip.version != 4 or ip.is_unspecified or ip.is_loopback or ip.is_link_local or ip.is_multicast:
            raise ValueError()
    except ValueError:
        raise PortalNotReady('认证页尚未提供可用 IPv4。') from None
    mac = variable(document, 'ss4').replace('-', '').replace(':', '')
    if not re.fullmatch(r'[0-9a-fA-F]{12}', mac):
        raise PortalNotReady('认证页终端参数尚未就绪。')
    port = re.search(r'\bauthloginport\s*=\s*(\d+)', document)
    if not port:
        raise PortalNotReady('认证端口尚未就绪。')
    if port.group(1) != '801':
        raise app.LoginError('实验版认证端口与已核实模板不符，未提交认证。')
    fields = PortalFields()
    fields.feed(document)
    if fields.captcha:
        raise app.LoginError('实验版检测到验证码，未提交认证。')
    suffix = next((value for value, label in fields.options
                   if app.operator_match(label, account['operator'])), None)
    # This portal renders the carrier selector in JS. The intercepted real
    # Unicom request established this mapping; do not guess other carriers.
    if suffix is None and 'Dr.COMWebLoginID_0.htm' in document and account['operator'] == '中国联通':
        suffix = '@unicom'
    if suffix is None or suffix not in ('@unicom', '@telecom', '@cmcc', ''):
        raise app.LoginError('实验版目前仅核实中国联通的动态模板；运营商未确认，未提交认证。')
    values = dict(c='Portal', a='login', callback='dr1004', login_method='1',
                  user_account=',0,' + account['username'] + suffix,
                  user_password=account['password'], wlan_user_ip=address,
                  wlan_user_ipv6='', wlan_user_mac=mac, wlan_ac_ip='', wlan_ac_name='',
                  jsVersion='3.3.3', v=str(secrets.randbelow(10000) + 10000))
    return 'http://172.16.8.22:801/eportal/?' + urlencode(values)


class PortalRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        if urlsplit(newurl).hostname != '172.16.8.22':
            raise app.LoginError('实验版阻止认证请求跳转至其他服务器。')
        return super().redirect_request(request, response, code, message, headers, newurl)


def connect(wait_seconds=5):
    account = app.read_account()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                        urllib.request.HTTPCookieProcessor(CookieJar()), PortalRedirect())
    opener.addheaders = [('User-Agent', 'Mozilla/5.0'), ('Referer', app.PORTAL)]
    app.LOG.info('实验模式：直接 HTTP，不启动 Edge 或 Node；本轮最多提交一次认证。')
    deadline = time.monotonic() + min(60, max(0.2, wait_seconds))
    url = None
    last_error = 'TimeoutError'
    attempt = 0
    while time.monotonic() < deadline:
        attempt += 1
        remaining = deadline - time.monotonic()
        try:
            app.LOG.info('检查认证就绪状态：第 %s 次读取页面（不提交账号）。', attempt)
            with opener.open(app.PORTAL, timeout=max(0.01, min(1.2, remaining))) as response:
                raw = response.read(1_000_000)
            try:
                document = raw.decode('utf-8')
            except UnicodeDecodeError:
                document = raw.decode('gb18030')
            url = build_request(document, account)
            app.LOG.info('认证页可访问且登录参数有效，立即提交，不再等待。')
            break
        except PortalNotReady as error:
            last_error = str(error)
        except app.LoginError:
            raise
        except Exception as error:
            last_error = type(error).__name__
        app.LOG.info('认证尚未就绪（%s），继续短暂检查。', last_error)
        time.sleep(min(0.15, max(0, deadline - time.monotonic())))
    if url is None:
        app.report_result('PAGE_TIMEOUT')
        raise app.LoginError(f'实验版等待认证就绪超时（{last_error}）；未提交认证。')
    app.LOG.info('已根据当次网页构造运营商、账号及终端参数，提交一次 HTTP 认证；参数不写入日志。')
    responded = False
    try:
        with opener.open(url, timeout=2) as response:
            responded = True
            app.LOG.info('HTTP 认证响应状态=%s。', response.status)
            # Do not persist response content, which may contain account data.
            response.read(32_000)
    except Exception as error:
        app.LOG.info('HTTP 认证提交后的响应不可用（%s），继续一次性 ping 检查。', type(error).__name__)
    if app.online(timeout=2):
        return app.finish_connection('HTTP实验登录操作已结束，ping联网检查通过。',
                                     'SUBMITTED_ONLINE' if responded else 'SUBMISSION_UNCONFIRMED_ONLINE')
    app.report_result('SUBMITTED_OFFLINE' if responded else 'SUBMISSION_UNCONFIRMED_OFFLINE')
    raise app.LoginError('HTTP实验已提交一次认证，但 ping 未收到回复；请使用稳定版测试。')
