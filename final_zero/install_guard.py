"""Keep installer replacement/uninstall out of a running desktop or CLI job."""
from __future__ import annotations

import ctypes
import sys

MUTEX_NAMES = ('FinalZero.Desktop', 'Global\\FinalZero.Desktop')
SYNCHRONIZE = 0x00100000


class InstallationGuard:
    def __init__(self, names=None):
        self.handles = []
        self.kernel = None
        self.names = tuple(MUTEX_NAMES if names is None else names)

    def acquire(self):
        if sys.platform != 'win32' or self.handles:
            return
        from ctypes import wintypes

        class SecurityAttributes(ctypes.Structure):
            _fields_ = [('nLength', wintypes.DWORD), ('lpSecurityDescriptor', ctypes.c_void_p),
                        ('bInheritHandle', wintypes.BOOL)]

        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateMutexExW.argtypes = (ctypes.POINTER(SecurityAttributes), wintypes.LPCWSTR,
                                              wintypes.DWORD, wintypes.DWORD)
        self.kernel.CreateMutexExW.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.kernel.LocalFree.argtypes = (ctypes.c_void_p,)
        self.kernel.LocalFree.restype = ctypes.c_void_p
        security = ctypes.WinDLL('advapi32', use_last_error=True)
        convert = security.ConvertStringSecurityDescriptorToSecurityDescriptorW
        convert.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p),
                            ctypes.POINTER(wintypes.DWORD))
        convert.restype = wintypes.BOOL
        descriptor = ctypes.c_void_p()
        # All accounts may keep/check this marker's lifetime. Nobody receives
        # modify-state/delete/DACL rights through this ACE. Inno's AppMutex check
        # uses OpenMutex(SYNCHRONIZE), so the same access works across sessions.
        if not convert('D:P(A;;0x00100000;;;WD)', 1, ctypes.byref(descriptor), None):
            raise ctypes.WinError(ctypes.get_last_error())
        attributes = SecurityAttributes(ctypes.sizeof(SecurityAttributes), descriptor, False)
        try:
            for name in self.names:
                handle = self.kernel.CreateMutexExW(ctypes.byref(attributes), name, 0, SYNCHRONIZE)
                if not handle:
                    raise ctypes.WinError(ctypes.get_last_error())
                self.handles.append(handle)
        except OSError:
            self.close()
            raise
        finally:
            self.kernel.LocalFree(descriptor)

    def close(self):
        if self.kernel is not None:
            for handle in self.handles:
                self.kernel.CloseHandle(handle)
        self.handles.clear()
