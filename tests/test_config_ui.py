import importlib.machinery
import importlib.util
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import Mock, patch


loader = importlib.machinery.SourceFileLoader('config_ui', str(Path(__file__).resolve().parents[1] / 'config_ui.pyw'))
spec = importlib.util.spec_from_loader(loader.name, loader)
ui = importlib.util.module_from_spec(spec)
loader.exec_module(ui)


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.root.withdraw()
        with patch.object(ui.campus_net, 'read_account', return_value={
                'username': 'fixture', 'password': 'fixture-password', 'operator': '中国联通'}), \
                patch.object(ui.ConfigWindow, 'read_startup'):
            self.app = ui.ConfigWindow(self.root)
        self.app.events.put(('startup', True))
        with patch.object(self.app, 'scan'):
            self.app.drain()

    def tearDown(self):
        self.app.close()

    def test_loads_masked_account_and_actual_startup_state(self):
        self.assertEqual(self.app.username.get(), 'fixture')
        self.assertTrue(self.app.startup.get())
        self.assertFalse(self.app.busy)
        password_entries = [child for child in self.app.root.winfo_children()[0].winfo_children()
                            if child.winfo_class() == 'TEntry' and child.cget('show')]
        self.assertEqual(len(password_entries), 1)

    def test_empty_password_does_not_start_test(self):
        self.app.password.set('')
        with patch.object(ui.threading, 'Thread') as thread:
            self.app.test()
        thread.assert_not_called()
        self.assertIn('填写', self.app.status.get())

    def test_testing_uses_silent_entry_and_shows_internet_success(self):
        process = Mock(returncode=0)
        process.poll.return_value = 0
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'logs').mkdir()

            def spawn(*args, **kwargs):
                run_id = kwargs['env']['SZCU_TEST_ID']
                (root / 'logs' / 'runs' / f'{run_id}.log').write_text('[RESULT:SUBMITTED_ONLINE] 已提交认证，联网检测通过。\n', encoding='utf-8')
                self.assertEqual(args[0], ['pythonw.exe', str(root / 'bootstrap.pyw')])
                self.assertEqual(kwargs['creationflags'], ui.subprocess.CREATE_NO_WINDOW)
                return process

            with patch.object(ui, 'ROOT', root), patch.object(ui, 'windowless_python', return_value='pythonw.exe'), \
                    patch.object(ui.subprocess, 'Popen', side_effect=spawn), \
                    patch.object(ui.campus_net, 'save_account') as save, \
                    patch.object(ui.campus_net, 'set_startup') as startup:
                self.app.work(('fixture', 'fixture-password', '中国联通', True, 'SZCU-331', 15), True)
            save.assert_called_once()
            startup.assert_not_called()
        self.app.drain()
        self.assertIn('已提交认证', self.app.status.get())
        self.assertNotIn('fixture-password', self.app.log.get('1.0', 'end'))

    def test_save_applies_changed_startup_setting(self):
        with patch.object(ui.campus_net, 'save_account'), patch.object(ui.campus_net, 'set_startup') as startup:
            self.app.work(('fixture', 'fixture-password', '中国联通', False, 'SZCU-331', 15), False)
        startup.assert_called_once_with(False)
        self.app.drain()
        self.assertFalse(self.app.startup_known)

    def test_scan_deduplicates_ssids_and_skips_bssids_and_hidden_networks(self):
        output = 'SSID 1 : 校园 WiFi\n BSSID 1 : aa:bb:cc:dd:ee:ff\nSSID 2 : 校园 WiFi\nSSID 3 : \n Network type : Infrastructure\nSSID 4 : My: WiFi\n'
        with patch.object(ui.subprocess, 'run', return_value=Mock(returncode=0, stdout=output.encode('mbcs'))):
            self.assertEqual(ui.scan_wifi(), ['校园 WiFi', 'My: WiFi'])
        with patch.object(ui.subprocess, 'run', return_value=Mock(returncode=0, stdout=output.replace('\n', '\r\n').encode('mbcs'))):
            self.assertEqual(ui.scan_wifi(), ['校园 WiFi', 'My: WiFi'])

    def test_target_change_updates_startup_even_when_still_enabled(self):
        with patch.object(ui.campus_net, 'save_account') as save, patch.object(ui.campus_net, 'set_startup') as startup:
            self.app.work(('fixture', 'fixture-password', '中国联通', True, 'Other WiFi', 15), False)
        save.assert_called_once_with('fixture', 'fixture-password', '中国联通', 'Other WiFi', 15)
        startup.assert_called_once_with(True)
        self.app.drain()
        self.assertEqual(self.app.startup_wifi_known, 'Other WiFi')

    def test_scan_preserves_saved_target_when_not_visible(self):
        self.app.events.put(('networks', ['Other WiFi']))
        self.app.drain()
        self.assertEqual(self.app.wifi.get(), 'SZCU-331')
        self.assertIn('Other WiFi', self.app.wifi_list.cget('values'))

    def test_wait_limit_is_validated_before_saving(self):
        self.app.wait_seconds.set(61)
        self.assertIsNone(self.app.settings())
        self.app.wait_seconds.set(30)
        self.assertEqual(self.app.settings()[-1], 30)

    def test_changed_wait_limit_updates_task(self):
        with patch.object(ui.campus_net, 'save_account') as save, patch.object(ui.campus_net, 'set_startup') as startup:
            self.app.work(('fixture', 'fixture-password', '中国联通', True, 'SZCU-331', 30), False)
        save.assert_called_once_with('fixture', 'fixture-password', '中国联通', 'SZCU-331', 30)
        startup.assert_called_once_with(True)
        self.app.drain()
        self.assertEqual(self.app.startup_wait_known, 30)

    def test_packaged_save_registers_packaged_startup_even_if_already_enabled(self):
        with patch.object(ui.sys, 'frozen', True, create=True), \
             patch.object(ui.campus_net, 'save_account'), \
             patch.object(ui.campus_net, 'set_startup') as startup:
            self.app.work(('fixture', 'fixture-password', '中国联通', True, 'SZCU-331', 15), False)
        startup.assert_called_once_with(True)

    def test_window_close_terminates_only_its_own_running_test(self):
        process = Mock()
        process.poll.return_value = None
        self.app.process = process
        self.app.close()
        process.terminate.assert_called_once()
        self.app.process = None
        self.app.close = lambda: None


if __name__ == '__main__':
    unittest.main()
