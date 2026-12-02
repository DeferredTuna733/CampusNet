"""Silent startup entry: records launch failures before application imports."""
from datetime import datetime
import os
from pathlib import Path
import sys
from runtime_paths import APP_ROOT, powershell_environment


def own_process_tree():
    """Windows closes this job on exit and terminates only our descendants."""
    import ctypes
    from ctypes import wintypes

    class BasicLimits(ctypes.Structure):
        _fields_ = [('ProcessTime', ctypes.c_int64), ('JobTime', ctypes.c_int64),
                    ('Flags', wintypes.DWORD), ('MinWorkingSet', ctypes.c_size_t),
                    ('MaxWorkingSet', ctypes.c_size_t), ('ActiveProcesses', wintypes.DWORD),
                    ('Affinity', ctypes.c_size_t), ('Priority', wintypes.DWORD),
                    ('Scheduling', wintypes.DWORD)]

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in
                    ('ReadOps', 'WriteOps', 'OtherOps', 'ReadBytes', 'WriteBytes', 'OtherBytes')]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [('Basic', BasicLimits), ('Io', IoCounters),
                    ('ProcessMemory', ctypes.c_size_t), ('JobMemory', ctypes.c_size_t),
                    ('PeakProcessMemory', ctypes.c_size_t), ('PeakJobMemory', ctypes.c_size_t)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = ExtendedLimits()
    limits.Basic.Flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    if not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess()):
        error = ctypes.get_last_error()
        kernel.CloseHandle(job)
        raise ctypes.WinError(error)
    # Keep the handle until process exit; closing it here would terminate us.
    return job


def record(message):
    directory = APP_ROOT / 'logs'
    directory.mkdir(parents=True, exist_ok=True)
    logfile = directory / 'startup.log'
    import re
    run_id = os.environ.get('SZCU_TEST_ID', '')
    if re.fullmatch(r'[A-Za-z0-9_-]{1,80}', run_id):
        directory = directory / 'runs'
        directory.mkdir(parents=True, exist_ok=True)
        logfile = directory / f'{run_id}.startup.log'
    if logfile.exists() and logfile.stat().st_size > 100_000:
        logfile.replace(directory / 'startup.previous.log')
    with logfile.open('a', encoding='utf-8') as stream:
        stream.write(f'{datetime.now():%Y-%m-%d %H:%M:%S} PID={os.getpid()} {message}\n')


if __name__ == '__main__':
    # Preserve logs as seen in the real login session before changing paths.
    directory = APP_ROOT / 'logs'
    directory.mkdir(parents=True, exist_ok=True)
    old_directory = Path(os.environ['LOCALAPPDATA']) / 'SZCUCampusNet'
    for name in ('startup.log', 'campus.log'):
        source = old_directory / name
        destination = directory / ('previous_' + name)
        if source.exists() and not destination.exists():
            destination.write_bytes(source.read_bytes())
    record('静默启动入口已执行。')
    try:
        process_job = own_process_tree()
        record('本程序子进程自动清理已启用。')
        import site
        site.addsitedir(str(APP_ROOT / '.venv' / 'Lib' / 'site-packages'))
        # Playwright starts a console-subsystem Node driver. Suppress console
        # allocation, not just window visibility, for this process's children.
        import asyncio
        import subprocess
        original_spawn = asyncio.create_subprocess_exec

        async def silent_spawn(*args, **kwargs):
            kwargs['creationflags'] = kwargs.get('creationflags', 0) | subprocess.CREATE_NO_WINDOW
            return await original_spawn(*args, **kwargs)

        asyncio.create_subprocess_exec = silent_spawn
        import campus_net
        if '--http-experiment' in sys.argv:
            sys.argv.remove('--http-experiment')
            import http_login_experiment
            campus_net.connect = http_login_experiment.connect
            record('本次为独立 HTTP 实验；常规开机任务仍使用稳定版 Edge。')
        import threading
        guard = None
        wait_seconds = 15
        if not any(argument in sys.argv for argument in ('--enable-startup', '--disable-startup')):
            wait_seconds = int(campus_net.read_account().get('wait_seconds', 15))
            if '--wait-seconds' in sys.argv:
                wait_seconds = int(sys.argv[sys.argv.index('--wait-seconds') + 1])
            wait_seconds = min(60, max(0, wait_seconds))
        protection_seconds = wait_seconds + 10

        if not any(argument in sys.argv for argument in ('--enable-startup', '--disable-startup')):
            guard_directory = APP_ROOT / 'logs'
            run_id = os.environ.get('SZCU_TEST_ID', '')
            import re
            if re.fullmatch(r'[A-Za-z0-9_-]{1,80}', run_id):
                guard_directory = guard_directory / 'runs'
                guard_log = guard_directory / f'{run_id}.popup.log'
            else:
                guard_log = guard_directory / 'windows-popup.log'
            guard_directory.mkdir(parents=True, exist_ok=True)
            compiled_guard = APP_ROOT / 'bin' / 'portal_guard.exe'
            if compiled_guard.exists():
                guard_command = [str(compiled_guard), str(guard_log), str(wait_seconds + 22)]
                record('使用预编译无控制台检测页处理器，不启动 PowerShell。')
            else:
                guard_command = ['powershell.exe', '-NoProfile', '-NonInteractive',
                                 '-ExecutionPolicy', 'Bypass', '-File',
                                 str(APP_ROOT / 'portal_guard.ps1'),
                                 '-LogFile', str(guard_log), '-LifetimeSeconds', str(wait_seconds + 22)]
                record('预编译处理器缺失，使用旧版兼容入口；重新安装可恢复轻量入口。')
            guard = subprocess.Popen(guard_command,
                                     env=powershell_environment(),
                                     creationflags=subprocess.CREATE_NO_WINDOW,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            record(f'检测页处理器已启动，PID={guard.pid}；核验地址后仅处理检测页。')

        def finish_success(message):
            # The owned Windows job terminates Edge/Node when we exit. Avoid
            # waiting on portal-related browser shutdown after Internet works.
            watchdog.cancel()
            campus_net.LOG.info(message)
            if guard is not None:
                campus_net.LOG.info('联网已成功；等待检测页处理完成，完成即退出，最多再等 10 秒。')
                try:
                    guard.wait(timeout=10)
                    record(f'检测页处理器已结束，退出码={guard.returncode}。')
                except subprocess.TimeoutExpired:
                    record('检测页处理时间结束，随本次任务清理处理器。')
            campus_net.LOG.info('联网成功，结束本次后台任务。')
            record('后台程序结束，退出码=0。')
            os._exit(0)

        campus_net.SUCCESS_EXIT = finish_success

        def finish_if_stuck():
            campus_net.report_result('PROCESS_TIMEOUT')
            campus_net.LOG.error('认证阶段超过保护上限 %s 秒，结束本次任务及其子进程，退出码=1。', protection_seconds)
            record(f'认证超过保护上限 {protection_seconds} 秒，结束本程序及其子进程。')
            os._exit(1)

        watchdog = threading.Timer(protection_seconds, finish_if_stuck)
        watchdog.daemon = True
        watchdog.start()
        result = campus_net.main()
        watchdog.cancel()
    except Exception as error:
        record(f'程序异常退出：{type(error).__name__}')
        result = 1
    record(f'后台程序结束，退出码={result}。')
    sys.exit(result)
