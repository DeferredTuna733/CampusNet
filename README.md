# CampusNet 苏州城市学院校园网自动联网

为苏州城市学院定制的自动联网软件，适用于 Windows。程序连接已保存在 Windows 中的目标 Wi-Fi，再使用 Edge 在校园认证页填写自己的账号和密码。可以手动测试联网，也可以配置为登录 Windows 后后台运行。校园网弹出验证码时，常规自动登录会停止并提示手动认证。

## 下载安装

在 [GitHub Releases](https://github.com/DeferredTuna733/CampusNet/releases/latest) 下载 **CampusNet-Setup.exe**，双击安装，然后从开始菜单打开 CampusNet。安装面向当前 Windows 帐户，无需另装 Python，电脑需已安装 Microsoft Edge。可在 Windows「设置 → 应用 → 已安装的应用」中卸载。

## 从源码运行

1. 安装 Python 3.10 或更新版本及 Microsoft Edge。
2. 将仓库克隆到一个固定的可写目录。
3. 双击 **安装.bat** 安装依赖。首次使用时，配置窗口会引导你选择目标 Wi-Fi、填写校园网账号并决定是否开启自启动。受密码保护的 Wi-Fi 需先在 Windows 中连接并保存。
4. 点击「保存并立即测试联网」验证配置。配置工具也可从项目目录手动运行。

```powershell
.\.venv\Scripts\python.exe .\config_ui.pyw
```

已存在本机账号配置时，安装脚本会启用当前用户的登录任务。要关闭，从配置窗口取消勾选自启动并保存，或运行 `campus_net.py --disable-startup`。

## 测试与打包

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip install -r build-requirements.txt
.\.venv\Scripts\python.exe build_release.py
.\installer\build.ps1
```

打包后生成 `release/CampusNet-Windows.zip`。解压整个文件夹，再运行其中的 `CampusNet.exe`。目标电脑需要 Microsoft Edge。

## 数据与适用范围

账号配置由 Windows DPAPI 按当前用户加密，存放在 `%LOCALAPPDATA%\SZCUCampusNet\account.json`。运行日志写到本地 `logs` 目录。配置窗口里的 HTTP 登录是独立的实验入口，登录任务使用 Edge 入口。默认配置和门户实现面向苏州城市学院校园网。

仓库包含源代码、构建脚本和测试。账号配置、运行日志、诊断输出、本机快捷方式与打包产物均排除在 Git 之外。
