import unittest
from unittest.mock import patch, MagicMock
from urllib.parse import urlsplit, parse_qs
import campus_net
import http_login_experiment as experiment


class HttpExperimentTests(unittest.TestCase):
    document = '''<!--Dr.COMWebLoginID_0.htm--><script>
v46ip='10.2.3.4';ss4='000000000000';authloginport=801;
</script>'''
    account = {'username': 'test+user', 'password': 'test&password=?', 'operator': '中国联通'}

    def test_captured_format_and_password_encoding(self):
        url = experiment.build_request(self.document, self.account)
        self.assertEqual(urlsplit(url).hostname, '172.16.8.22')
        values = parse_qs(urlsplit(url).query)
        self.assertEqual(values['user_account'], [',0,test+user@unicom'])
        self.assertEqual(values['user_password'], ['test&password=?'])
        self.assertEqual(values['wlan_user_ip'], ['10.2.3.4'])

    def test_missing_current_ip_does_not_reuse_captured_ip(self):
        with self.assertRaises(campus_net.LoginError):
            experiment.build_request(self.document.replace('10.2.3.4', ''), self.account)

    def test_unknown_dynamic_carrier_is_not_guessed(self):
        with self.assertRaises(campus_net.LoginError):
            experiment.build_request(self.document, dict(self.account, operator='中国移动'))

    def test_cross_host_redirect_is_blocked(self):
        with self.assertRaises(campus_net.LoginError):
            experiment.PortalRedirect().redirect_request(None, None, 302, '', {}, 'http://example.com/login')

    def test_one_submission_and_one_ping_check(self):
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.read.side_effect = [self.document.encode(), b'callback({"result":1})']
        with patch.object(experiment.app, 'read_account', return_value=self.account), \
             patch.object(experiment.urllib.request, 'build_opener', return_value=opener), \
             patch.object(experiment.app, 'online', return_value=True) as online:
            self.assertIn('ping联网检查通过', experiment.connect())
        self.assertEqual(opener.open.call_count, 2)  # Fetch page, then one login.
        online.assert_called_once()

    def test_page_wait_retries_do_not_repeat_authentication(self):
        opener = MagicMock()
        page = MagicMock()
        page.__enter__.return_value.read.return_value = self.document.encode()
        login = MagicMock()
        login.__enter__.return_value.read.return_value = b'callback({"result":1})'
        opener.open.side_effect = [TimeoutError(), page, login]
        with patch.object(experiment.app, 'read_account', return_value=self.account), \
             patch.object(experiment.urllib.request, 'build_opener', return_value=opener), \
             patch.object(experiment.time, 'sleep'), \
             patch.object(experiment.app, 'online', return_value=True):
            experiment.connect()
        calls = opener.open.call_args_list
        self.assertEqual(calls[0].args[0], campus_net.PORTAL)
        self.assertEqual(calls[1].args[0], campus_net.PORTAL)
        self.assertEqual(len([call for call in calls if 'a=login' in call.args[0]]), 1)

    def test_ready_page_submits_without_sleep(self):
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.read.side_effect = [self.document.encode(), b'{}']
        with patch.object(experiment.app, 'read_account', return_value=self.account), \
             patch.object(experiment.urllib.request, 'build_opener', return_value=opener), \
             patch.object(experiment.time, 'sleep') as sleep, \
             patch.object(experiment.app, 'online', return_value=True):
            experiment.connect()
        sleep.assert_not_called()

    def test_unassigned_address_is_not_ready(self):
        for address in ('0.0.0.0', '169.254.1.2', '127.0.0.1'):
            with self.assertRaises(experiment.PortalNotReady):
                experiment.build_request(self.document.replace('10.2.3.4', address), self.account)

    def test_successful_http_response_without_parameters_is_rechecked(self):
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.read.side_effect = [b'<html>Waiting</html>', self.document.encode(), b'{}']
        with patch.object(experiment.app, 'read_account', return_value=self.account), \
             patch.object(experiment.urllib.request, 'build_opener', return_value=opener), \
             patch.object(experiment.time, 'sleep'), \
             patch.object(experiment.app, 'online', return_value=True):
            experiment.connect()
        calls = opener.open.call_args_list
        self.assertEqual(len(calls), 3)
        self.assertEqual(len([call for call in calls if 'a=login' in call.args[0]]), 1)
