import unittest
from operator_binding import BindingSession, ServiceError, CaptchaRequired, parse_form

HTML='<form action="/Self/service/bind-operator"><input name="csrftoken" value="token"><input name="FLDEXTRA1" value="old"><input name="FLDEXTRA2"><input name="FLDEXTRA3"><input name="FLDEXTRA4"><input name="FLDEXTRA5"><input name="FLDEXTRA6"></form>'
class BindingTests(unittest.TestCase):
    def session(self):
        s=BindingSession(); s.form=parse_form(HTML,('csrftoken',)); s.accounts=('old','',''); return s
    def test_login_uses_trailing_slash_and_requires_user_captcha(self):
        s=BindingSession(); urls=[]
        def request(url,fields=None):
            urls.append(url)
            return '<form action="/Self/login/verify"><input name="account"><input name="password"><input name="code"></form>'
        s.request=request; s.captcha=lambda:'image'
        with self.assertRaises(CaptchaRequired):s.login('test','password')
        self.assertEqual(urls,['login/'])
    def test_login_failure_is_explicit(self):
        s=BindingSession()
        form='<form action="/Self/login/verify"><input name="account"><input name="password"><input name="code"></form>'
        s.login_form=parse_form(form,('account','password'))
        s.request=lambda *args:form+'验证码错误'
        with self.assertRaisesRegex(ServiceError,'验证码错误'):s.login('test','password','1234')
    def test_missing_form(self):
        with self.assertRaises(ServiceError):parse_form('<html>login</html>',('csrftoken',))
    def test_requires_password_for_changed_account(self):
        with self.assertRaises(ServiceError):self.session().submit(('new','',''),('','',''))
    def test_refuses_unbind(self):
        with self.assertRaises(ServiceError):self.session().submit(('','',''),('','',''))
    def test_preserves_other_fields_and_token(self):
        s=self.session(); calls=[]
        def request(url,fields=None):
            calls.append((url,fields))
            return HTML.replace('value="old"','value="new"')
        s.request=request
        self.assertEqual(s.submit(('new','',''),('secret','','')),('new','',''))
        self.assertEqual(calls[0][1]['csrftoken'],'token')
        self.assertEqual(calls[0][1]['FLDEXTRA2'],'secret')
        self.assertEqual(calls[0][1]['FLDEXTRA3'],'')
    def test_uncertain_write_cannot_repeat(self):
        s=self.session()
        def fail(*args):raise ServiceError('offline')
        s.request=fail
        with self.assertRaises(ServiceError):s.submit(('old','',''),('secret','',''))
        self.assertIsNone(s.form)
    def test_wrong_host_rejected(self):
        with self.assertRaises(ServiceError):self.session().request('http://example.com/')
if __name__=='__main__':unittest.main()
