"""Windowless packaged entry: configuration UI or explicit background worker."""
import json
from pathlib import Path
import runpy
import sys
from runtime_paths import APP_ROOT, BUNDLE_ROOT, powershell_environment


if '--self-test' in sys.argv:
    import tkinter as tk
    import subprocess
    import time
    import config_instance
    import connection_results
    import http_login_experiment
    from playwright.sync_api import sync_playwright
    from playwright._impl._driver import compute_driver_executable
    result = {'frozen': bool(getattr(sys, 'frozen', False)), 'python_runtime': sys.version.split()[0]}
    try:
        root = tk.Tk()
        root.withdraw()
        root.update()
        root.destroy()
        result['tkinter'] = True
        ui = runpy.run_path(str(BUNDLE_ROOT / 'config_ui.pyw'), run_name='package_ui_probe')
        root = tk.Tk()
        root.withdraw()
        app = ui['ConfigWindow'](root)
        deadline = time.monotonic() + 8
        while app.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(0.02)
        result['configuration_ui'] = not app.busy and app.startup_known is not None
        app.close()
        executable, entrypoint = compute_driver_executable()
        result['driver_files'] = Path(executable).exists() and Path(entrypoint).exists()
        result['guard'] = (APP_ROOT / 'bin' / 'portal_guard.exe').exists()
        guard_test = subprocess.run([str(APP_ROOT / 'bin' / 'portal_guard.exe'), '--validate'],
                                    capture_output=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
        result['guard_validated'] = guard_test.returncode == 0
        command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                   str(APP_ROOT / 'startup.ps1'), '-Mode', 'enable', '-AppExe', sys.executable, '-ValidateOnly']
        task = subprocess.run(command, capture_output=True, timeout=10,
                              creationflags=subprocess.CREATE_NO_WINDOW, env=powershell_environment())
        if task.returncode == 0:
            action = json.loads(task.stdout.decode('utf-8-sig'))
            result['startup_action'] = action['Execute'] == sys.executable and action['Arguments'] == '--worker'
        else:
            result['startup_action'] = False
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='msedge', headless=True)
            page = browser.new_page()
            page.goto('about:blank')
            browser.close()
        result['headless_edge'] = True
        result['success'] = all(result.get(name) for name in ('tkinter', 'configuration_ui', 'driver_files', 'guard', 'guard_validated', 'startup_action', 'headless_edge'))
    except Exception as error:
        result['success'] = False
        result['error_type'] = type(error).__name__
        if isinstance(error, ImportError):
            result['import_error'] = str(error)
    (APP_ROOT / 'logs').mkdir(exist_ok=True)
    (APP_ROOT / 'logs' / 'package-self-test.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    raise SystemExit(0 if result['success'] else 1)

if '--worker' in sys.argv:
    sys.argv.remove('--worker')
    runpy.run_path(str(BUNDLE_ROOT / 'bootstrap.pyw'), run_name='__main__')
else:
    runpy.run_path(str(BUNDLE_ROOT / 'config_ui.pyw'), run_name='__main__')
