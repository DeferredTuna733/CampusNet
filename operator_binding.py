"""Isolated self-service session. Never stores credentials or logs request bodies."""
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request, HTTPRedirectHandler
from urllib.parse import urljoin, urlsplit, urlencode

BASE = 'http://202.195.143.155:8080/Self/'
OPERATORS = ('中国电信', '中国移动', '中国联通')

class ServiceError(Exception):
    pass

class CaptchaRequired(ServiceError):
    def __init__(self, image):
        super().__init__('请填写图片验证码后再次登录。')
        self.image = image

class FormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self.current = None
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.current = {'action': attrs.get('action', ''), 'fields': {}}
            self.forms.append(self.current)
        elif tag == 'input' and self.current is not None and attrs.get('name'):
            self.current['fields'][attrs['name']] = attrs.get('value', '')
    def handle_endtag(self, tag):
        if tag == 'form':
            self.current = None

def parse_form(html, required):
    parser = FormParser()
    parser.feed(html)
    for form in parser.forms:
        if all(name in form['fields'] for name in required):
            return form
    raise ServiceError('未找到所需表单。请确认连接校园网，或在网页检查是否需要验证码。')

class SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlsplit(newurl).netloc != urlsplit(BASE).netloc:
            raise ServiceError('服务跳转到其他地址，已停止。')
        return super().redirect_request(req, fp, code, msg, headers, newurl)

class BindingSession:
    def __init__(self):
        self.opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()), SameHostRedirect())
        self.form = None
        self.accounts = None
        self.login_form = None
    def request(self, url, fields=None):
        target = urljoin(BASE, url)
        if urlsplit(target).netloc != urlsplit(BASE).netloc:
            raise ServiceError('服务地址异常，已停止请求。')
        req = Request(target, data=None if fields is None else urlencode(fields).encode(),
                      headers={'User-Agent': 'Mozilla/5.0', 'Referer': BASE})
        try:
            with self.opener.open(req, timeout=12) as response:
                if urlsplit(response.url).netloc != urlsplit(BASE).netloc:
                    raise ServiceError('服务跳转到其他地址，已停止。')
                body = response.read(2_000_000)
                charset = response.headers.get_content_charset()
                if not charset:
                    prefix = body[:4096].lower()
                    charset = 'gb18030' if b'gbk' in prefix or b'gb2312' in prefix else 'utf-8'
                return body.decode(charset, errors='replace')
        except ServiceError:
            raise
        except Exception:
            raise ServiceError('无法访问自助服务系统，请检查校园网连接。') from None
    def captcha(self):
        import base64
        try:
            with self.opener.open(BASE + 'login/randomCode', timeout=12) as response:
                if not response.headers.get_content_type().startswith('image/'):
                    raise ServiceError('验证码加载失败，请重新读取。')
                return base64.b64encode(response.read(200_000)).decode('ascii')
        except ServiceError:
            raise
        except Exception:
            raise ServiceError('验证码加载失败，请检查校园网连接。') from None
    def login(self, account, password, code=''):
        if self.login_form is None:
            self.login_form = parse_form(self.request('login/'), ('account', 'password'))
        if not code:
            raise CaptchaRequired(self.captcha())
        login = self.login_form
        self.login_form = None
        fields = dict(login['fields'])
        fields.update(account=account, password=password, code=code)
        result = self.request(login['action'], fields)
        try:
            parse_form(result, ('account', 'password'))
        except ServiceError:
            pass
        else:
            if '验证码错误' in result:
                raise ServiceError('验证码错误或已过期，请重新读取验证码。')
            raise ServiceError('学校未接受登录，请在自助服务网页核对账号密码。')
        self.refresh()
        return self.accounts
    def refresh(self):
        self.form = parse_form(self.request('service/operatorId'),
                               ('csrftoken', 'FLDEXTRA1', 'FLDEXTRA3', 'FLDEXTRA5'))
        self.accounts = tuple(self.form['fields'][f'FLDEXTRA{i}'] for i in (1, 3, 5))
    def submit(self, accounts, passwords):
        if self.form is None:
            raise ServiceError('请先登录并读取当前绑定。')
        if len(accounts) != 3 or len(passwords) != 3:
            raise ServiceError('绑定信息不完整。')
        for index, (account, password) in enumerate(zip(accounts, passwords)):
            if account != self.accounts[index] and not password:
                raise ServiceError('修改账号时必须填写对应运营商密码；本工具不执行空账号解绑。')
            if self.accounts[index] and not account:
                raise ServiceError('本工具不执行解绑，请在自助服务网页操作。')
        fields = dict(self.form['fields'])
        for index, (account, password) in enumerate(zip(accounts, passwords)):
            fields[f'FLDEXTRA{index * 2 + 1}'] = account
            fields[f'FLDEXTRA{index * 2 + 2}'] = password
        action = self.form['action']
        self.form = None  # Never repeat an uncertain write automatically.
        self.request(action, fields)
        self.refresh()
        if tuple(accounts) != self.accounts:
            raise ServiceError('提交后读取的账号与输入不一致，请在网页检查结果。不要连续重复提交。')
        return self.accounts
