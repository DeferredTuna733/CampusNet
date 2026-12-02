"""Per-session configuration window ownership and activation signal."""
import ctypes
from ctypes import wintypes
import time


class ConfigInstance:
    def __init__(self, name='SZCUCampusNetConfig'):
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel.CreateMutexW.restype = wintypes.HANDLE
        self.kernel.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel.CreateEventW.restype = wintypes.HANDLE
        self.kernel.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel.OpenEventW.restype = wintypes.HANDLE
        self.kernel.SetEvent.argtypes = [wintypes.HANDLE]
        self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.event_name = 'Local\\' + name + 'Activate'
        self.mutex = self.kernel.CreateMutexW(None, False, 'Local\\' + name + 'Mutex')
        if not self.mutex:
            raise ctypes.WinError(ctypes.get_last_error())
        self.primary = ctypes.get_last_error() != 183
        self.event = None
        if self.primary:
            self.event = self.kernel.CreateEventW(None, False, False, self.event_name)
            if not self.event:
                error = ctypes.get_last_error()
                self.close()
                raise ctypes.WinError(error)

    def activate_existing(self):
        # The first launch might still be creating its activation event.
        for _ in range(20):
            event = self.kernel.OpenEventW(0x0002, False, self.event_name)
            if event:
                try:
                    return bool(self.kernel.SetEvent(event))
                finally:
                    self.kernel.CloseHandle(event)
            time.sleep(0.05)
        return False

    def activation_requested(self):
        return bool(self.event) and self.kernel.WaitForSingleObject(self.event, 0) == 0

    def close(self):
        if self.event:
            self.kernel.CloseHandle(self.event)
            self.event = None
        if self.mutex:
            self.kernel.CloseHandle(self.mutex)
            self.mutex = None


def watch_activation(root, instance):
    if instance.activation_requested():
        root.deiconify()
        root.lift()
        root.focus_force()
    root.after(100, lambda: watch_activation(root, instance))
