"""Exercise real Edge against a local fixture; never submit a campus account."""
import unittest
from playwright.sync_api import sync_playwright

import campus_net as app


HTML = '''<html><head><meta charset="utf-8"></head><body><form onsubmit="event.preventDefault(); document.body.dataset.submitted='yes'">
<select><option value="0">请选择运营商</option><option value="2">中国电信</option>
<option value="3">中国联通</option></select>
<input placeholder="学工号"><input type="password" placeholder="数字门户密码">
<button type="submit">登录</button></form></body></html>'''

# Field names and carrier values observed on the user's actual portal. Dummy
# account values only; hidden fields precede the editable login form.
REAL_FORM = '''<html><head><meta charset="utf-8"></head><body>
<form><input name="DDDDD" type="hidden"><input name="upass" type="hidden">
<input name="0MKKey" type="hidden"></form>
<form onsubmit="event.preventDefault(); document.body.dataset.submitted='yes'">
<select name="ISP_select"><option value="-1">请选择运营商</option>
<option value="@telecom">中国电信</option><option value="@cmcc">中国移动</option>
<option value="@unicom">中国联通</option><option value="">校园内网</option></select>
<input name="DDDDD" placeholder="学工号"><input name="upass" type="password" placeholder="数字门户密码">
<input name="captcha" placeholder="随机验证码" style="display:none">
<input type="reset" value="重置"><input type="submit" name="0MKKey" value="登录">
</form></body></html>'''


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(channel='msedge', headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def page(self, html):
        context = self.browser.new_context(service_workers='block')
        self.addCleanup(context.close)
        page = context.new_page()
        page.route(app.PORTAL, lambda route: route.fulfill(body=html, content_type='text/html'))
        page.goto(app.PORTAL)
        page.unroute(app.PORTAL)
        return page

    def test_screenshot_style_form_selects_unicom_and_submits(self):
        page = self.page(HTML)
        app.fill_login(page, {'username': 'test-student', 'password': 'test-secret', 'operator': '中国联通'})
        self.assertEqual(page.locator('select').input_value(), '3')
        self.assertEqual(page.locator('input[type=password]').input_value(), 'test-secret')
        self.assertEqual(page.locator('body').get_attribute('data-submitted'), 'yes')

    def test_missing_operator_does_not_fill_credentials(self):
        page = self.page(HTML.replace('中国联通', '请选择'))
        with self.assertRaisesRegex(app.LoginError, '运营商'):
            app.fill_login(page, {'username': 'test-student', 'password': 'test-secret', 'operator': '中国联通'})
        self.assertEqual(page.locator('input[type=password]').input_value(), '')
        self.assertIsNone(page.locator('body').get_attribute('data-submitted'))

    def test_untrusted_page_does_not_fill_credentials(self):
        context = self.browser.new_context()
        self.addCleanup(context.close)
        page = context.new_page()
        page.set_content(HTML)
        with self.assertRaises(app.LoginError):
            app.fill_login(page, {'username': 'test-student', 'password': 'test-secret', 'operator': '中国联通'})
        self.assertEqual(page.locator('input[type=password]').input_value(), '')

    def test_real_field_names_skip_hidden_fields_and_reset(self):
        page = self.page(REAL_FORM)
        app.fill_login(page, {'username': 'test-student', 'password': 'test-secret', 'operator': '中国联通'})
        self.assertEqual(page.locator('select').input_value(), '@unicom')
        self.assertEqual(page.locator('input[type=hidden][name=DDDDD]').input_value(), '')
        self.assertEqual(page.locator('input[placeholder="学工号"]').input_value(), 'test-student')
        self.assertEqual(page.locator('body').get_attribute('data-submitted'), 'yes')

    def test_visible_captcha_stops_before_filling_or_submitting(self):
        page = self.page(REAL_FORM.replace('style="display:none"', ''))
        with self.assertRaisesRegex(app.LoginError, '验证码'):
            app.fill_login(page, {'username': 'test-student', 'password': 'test-secret', 'operator': '中国联通'})
        self.assertEqual(page.locator('input[type=password]').input_value(), '')
        self.assertIsNone(page.locator('body').get_attribute('data-submitted'))

    def test_real_form_post_and_server_response_are_recorded(self):
        form = REAL_FORM.replace(
            'onsubmit="event.preventDefault(); document.body.dataset.submitted=\'yes\'"',
            'method="post"')
        page = self.page(form)
        page.route(app.PORTAL, lambda route: route.fulfill(
            body='<html><meta charset="utf-8"><body>登录成功</body></html>', content_type='text/html'))
        attempt = app.record_authentication(page)
        app.fill_login(page, {'username': 'test-student', 'password': 'test-secret', 'operator': '中国联通'})
        page.get_by_text('登录成功').wait_for()
        self.assertTrue(attempt['sent'])
        self.assertEqual(attempt['status'], 200)

    def test_drcom_jsonp_get_login_is_recorded(self):
        form = REAL_FORM.replace(
            'onsubmit="event.preventDefault(); document.body.dataset.submitted=\'yes\'"',
            '''onsubmit="event.preventDefault(); var s=document.createElement('script');
            s.src='/login?callback=authCallback&amp;DDDDD=test-student%40unicom&amp;upass=test-secret';
            document.body.appendChild(s)"''')
        form = form.replace('</body>', '''<script>function authCallback(data) {
            document.body.dataset.authenticated = data.result;
        }</script></body>''')
        page = self.page(form)
        page.route('**/login?**', lambda route: route.fulfill(
            body='authCallback({"result":1});', content_type='application/javascript'))
        attempt = app.record_authentication(page)
        app.fill_login(page, {'username': 'test-student', 'password': 'test-secret', 'operator': '中国联通'})
        page.wait_for_function("document.body.dataset.authenticated === '1'")
        app.update_authentication(attempt)
        self.assertTrue(attempt['sent'])
        self.assertEqual(attempt['status'], 200)
        self.assertTrue(attempt['result'])

    def test_drcom_waits_for_script_before_clicking_login(self):
        form = REAL_FORM.replace(
            '<form onsubmit="event.preventDefault(); document.body.dataset.submitted=\'yes\'">',
            '<form name="f1" onsubmit="return ee(1)">')
        form = form.replace('</body>', '''<script>setTimeout(function() {
            window.login = {init:function(){}};
            window.ee = function(){ document.body.dataset.submitted='script-ready'; return false; };
        }, 300);</script></body>''')
        page = self.page(form)
        app.fill_login(page, {'username': 'test-student', 'password': 'test-secret', 'operator': '中国联通'})
        self.assertEqual(page.locator('body').get_attribute('data-submitted'), 'script-ready')

    def test_real_success_page_title_is_recognized(self):
        page = self.page('<html><meta charset="utf-8"><title>注销页</title><body>用户服务</body></html>')
        self.assertTrue(app.portal_already_logged_in(page))


if __name__ == '__main__':
    unittest.main()
