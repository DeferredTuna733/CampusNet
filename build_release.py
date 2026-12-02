"""Build a portable Windows folder without bundling accounts or test logs."""
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile
from runtime_paths import powershell_environment

root = Path(__file__).resolve().parent
subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
                str(root / 'build_portal_guard.ps1')], check=True, creationflags=subprocess.CREATE_NO_WINDOW,
               env=powershell_environment())
command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--windowed', '--onedir',
           '--name', 'CampusNet', '--distpath', str(root / 'release'),
           '--workpath', str(root / 'build' / 'pyinstaller'), '--specpath', str(root / 'build'),
           '--log-level', 'WARN', '--collect-all', 'playwright',
           '--hidden-import', 'campus_net', '--hidden-import', 'http_login_experiment',
           '--hidden-import', 'binding_ui', '--hidden-import', 'operator_binding',
           '--hidden-import', 'config_instance', '--hidden-import', 'connection_results',
           '--hidden-import', 'tkinter', '--hidden-import', 'tkinter.ttk',
           '--hidden-import', 'queue', '--hidden-import', 'uuid',
           '--add-data', str(root / 'bootstrap.pyw') + ';.',
           '--add-data', str(root / 'config_ui.pyw') + ';.', str(root / 'application.py')]
subprocess.run(command, cwd=root, check=True)
folder = root / 'release' / 'CampusNet'
(folder / 'bin').mkdir(exist_ok=True)
shutil.copy2(root / 'bin' / 'portal_guard.exe', folder / 'bin' / 'portal_guard.exe')
shutil.copy2(root / 'startup.ps1', folder / 'startup.ps1')
(folder / '使用说明.txt').write_text(
    '校园网配置与自动登录（Windows）\n\n'
    '1. 完整解压整个 CampusNet 文件夹到固定位置，勿只复制 EXE。\n'
    '2. 双击 CampusNet.exe 打开配置工具，无需安装 Python。\n'
    '3. 选择目标 Wi-Fi、填写自己的账号密码，勾选自启动并保存。\n'
    '4. 首次使用有密码的 Wi-Fi，需先在 Windows 中连接并保存该网络。\n'
    '5. 普通测试和开机使用稳定 Edge 登录；HTTP 按钮为独立实验。\n'
    '6. 系统需已安装 Microsoft Edge；保留 _internal、bin 及 startup.ps1。\n'
    '7. 日志在本文件夹 logs 目录；账号使用当前 Windows 用户加密保存。\n'
    '8. 开启自启动后勿移动文件夹；移到新位置需重新保存自启动配置。\n\n'
    '发行包不包含开发者的账号密码、测试日志或老版本备份。\n', encoding='utf-8')
archive_path = root / 'release' / 'CampusNet-Windows.zip'
with zipfile.ZipFile(archive_path, 'w', zipfile.ZIP_DEFLATED) as archive:
    for file in folder.rglob('*'):
        if file.is_file() and 'logs' not in file.relative_to(folder).parts:
            archive.write(file, 'CampusNet/' + file.relative_to(folder).as_posix())
print('Executable:', folder / 'CampusNet.exe')
print('Portable ZIP:', archive_path)
