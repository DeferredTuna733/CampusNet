import json
import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import campus_net as app


class CampusTests(unittest.TestCase):
    def test_target_wifi_is_saved_and_used_for_connection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(app, 'DATA', root), patch.object(app, 'CONFIG', root / 'account.json'):
                app.save_account('fixture', 'fixture-password', '中国联通', 'Other WiFi')
                self.assertEqual(app.read_account()['wifi'], 'Other WiFi')
                with patch.object(app.subprocess, 'run', side_effect=[MagicMock(returncode=0, stdout=b'SSID : Elsewhere\n'), MagicMock(returncode=0)]) as run:
                    app.connect_wifi()
                self.assertIn('name=Other WiFi', run.call_args.args[0])

    def test_already_online_message_is_not_a_password_rejection(self):
        response = MagicMock()
        message = base64.b64encode('IP已经在线，请勿重复登录'.encode('utf-8')).decode('ascii')
        response.body.return_value = json.dumps({'result': '0', 'ret_code': 2, 'msg': message}).encode('utf-8')
        attempt = {'_response': response, 'result': None}
        app.update_authentication(attempt)
        self.assertIsNone(attempt['result'])
        self.assertTrue(attempt['_parsed'])
    def test_chinese_drcom_response_is_decoded(self):
        response = MagicMock()
        response.body.return_value = 'callback({"result":1,"msg":"登录成功"});'.encode('gb18030')
        attempt = {'_response': response, 'result': None}
        app.update_authentication(attempt)
        self.assertTrue(attempt['result'])

    def test_ping_stops_after_first_echo_reply(self):
        with patch.object(app.subprocess, 'run', return_value=MagicMock(returncode=0, stdout=b'Reply: TTL=52')) as run:
            self.assertTrue(app.online())
        self.assertEqual(run.call_count, 1)

    def test_ping_falls_back_once_and_does_not_accept_unreachable(self):
        with patch.object(app.subprocess, 'run', side_effect=[MagicMock(returncode=0, stdout=b'Destination host unreachable.'), MagicMock(returncode=0, stdout=b'Reply: TTL=50')]) as run:
            self.assertTrue(app.online())
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0][-1], 'bilibili.com')

    def test_ping_failure_does_not_retry_forever(self):
        with patch.object(app.subprocess, 'run', return_value=MagicMock(returncode=1, stdout=b'Timed out')) as run:
            self.assertFalse(app.online())
        self.assertEqual(run.call_count, 2)

    def test_logged_in_portal_is_not_treated_as_a_new_login(self):
        with patch.object(app, 'read_account', return_value={}), \
             patch.object(app, 'online', return_value=True), \
             patch.object(app, 'fill_login') as submit, \
             patch('playwright.sync_api.sync_playwright') as driver:
            browser = driver.return_value.__enter__.return_value.chromium.launch.return_value
            page = browser.new_context.return_value.new_page.return_value
            page.url = app.PORTAL
            page.locator.return_value.first.wait_for.side_effect = TimeoutError()
            page.locator.return_value.inner_text.return_value = '您已经登录'
            self.assertIn('ping联网检查通过', app.connect())
            submit.assert_not_called()
            browser.close.assert_called_once()

    def test_dpapi_roundtrip_and_no_plaintext(self):
        secret = '测试密码-Example123!'
        encrypted = app.protect(secret)
        self.assertNotIn(secret, encrypted)
        self.assertEqual(app.protect(encrypted, decrypt=True), secret)

    def test_account_storage_and_corruption(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(app, 'DATA', root), patch.object(app, 'CONFIG', root / 'account.json'):
                app.save_account(' 202612345 ', 'TestPassword!', '中国联通')
                raw = app.CONFIG.read_text(encoding='utf-8')
                self.assertNotIn('202612345', raw)
                self.assertNotIn('TestPassword!', raw)
                self.assertEqual(app.read_account()['username'], '202612345')
                app.CONFIG.write_text('{}', encoding='utf-8')
                with self.assertRaises(app.LoginError):
                    app.read_account()

    def test_only_expected_portal_host_is_trusted(self):
        self.assertTrue(app.trusted_page('http://172.16.8.22/eportal/index.html'))
        for url in ('http://172.16.8.22.example.com/', 'http://172.16.8.220/',
                    'http://172.16.8.22@evil.example/', 'file:///172.16.8.22'):
            self.assertFalse(app.trusted_page(url))

    def test_unicom_does_not_match_default_or_other_carrier(self):
        self.assertTrue(app.operator_match('中国联通', '中国联通'))
        self.assertTrue(app.operator_match('联通用户', '中国联通'))
        self.assertFalse(app.operator_match('请选择运营商', '中国联通'))
        self.assertFalse(app.operator_match('中国电信', '中国联通'))

    def test_vpn_internet_does_not_skip_portal_login(self):
        with patch.object(app, 'read_account', return_value={}), \
             patch.object(app, 'online', return_value=True), \
             patch.object(app, 'record_authentication', return_value={'sent': True, 'status': 200}), \
             patch.object(app, 'fill_login') as submit, \
             patch('playwright.sync_api.sync_playwright') as driver:
            browser = driver.return_value.__enter__.return_value.chromium.launch.return_value
            page = browser.new_context.return_value.new_page.return_value
            page.url = app.PORTAL
            page.locator.return_value.inner_text.return_value = ''
            self.assertIn('ping联网检查通过', app.connect())
            submit.assert_called_once_with(page, {})
            browser.close.assert_called_once()

    def test_ping_success_does_not_require_portal_response(self):
        with patch.object(app, 'read_account', return_value={}), \
             patch.object(app, 'online', return_value=True) as network, \
             patch.object(app, 'record_authentication', return_value={'sent': False, 'status': None}), \
             patch.object(app, 'fill_login'), \
             patch.object(app.time, 'sleep'), \
             patch('playwright.sync_api.sync_playwright') as driver:
            browser = driver.return_value.__enter__.return_value.chromium.launch.return_value
            page = browser.new_context.return_value.new_page.return_value
            page.url = app.PORTAL
            page.locator.return_value.inner_text.return_value = ''
            self.assertIn('ping联网检查通过', app.connect())
            network.assert_called_once()
            browser.close.assert_called_once()

    def test_ping_failure_is_reported_after_one_check(self):
        with patch.object(app, 'read_account', return_value={}), \
             patch.object(app, 'online', return_value=False) as network, \
             patch.object(app, 'fill_login'), \
             patch('playwright.sync_api.sync_playwright') as driver:
            browser = driver.return_value.__enter__.return_value.chromium.launch.return_value
            page = browser.new_context.return_value.new_page.return_value
            page.url = app.PORTAL
            page.locator.return_value.inner_text.return_value = '账号或密码错误'
            with self.assertRaisesRegex(app.LoginError, 'ping 检查未收到回复'):
                app.connect()
            browser.close.assert_called_once()


if __name__ == '__main__':
    unittest.main()
