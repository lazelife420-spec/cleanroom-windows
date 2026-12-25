"""The installer detects every active Final Zero instance, including CLI jobs."""
import ctypes
import sys
import uuid

import pytest

from final_zero.install_guard import InstallationGuard, MUTEX_NAMES
from tests.test_qt_desktop import qt_app as qt_fixture

qt_app = qt_fixture


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows named mutex contract')
def test_guard_lifetime_and_multiple_instances():
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.OpenMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    first, second = InstallationGuard(), InstallationGuard()
    try:
        first.acquire()
        second.acquire()
        first.close()
        for name in MUTEX_NAMES:
            handle = kernel.OpenMutexW(0x00100000, False, name)
            assert handle, name
            kernel.CloseHandle(handle)
        second.close()
        assert not first.handles and not second.handles
    finally:
        first.close()
        second.close()


def test_entry_releases_guard_after_failure(monkeypatch):
    from final_zero import app
    released = []
    monkeypatch.setattr(InstallationGuard, 'acquire', lambda self: None)
    monkeypatch.setattr(InstallationGuard, 'close', lambda self: released.append(True))
    def fail(argv):
        raise ValueError('simulated startup failure')
    monkeypatch.setattr(app, '_main', fail)
    with pytest.raises(ValueError, match='simulated startup failure'):
        app.main([])
    assert released == [True]


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows named mutex ACL')
def test_global_guard_grants_only_synchronize_to_everyone(monkeypatch):
    import win32security
    from final_zero import install_guard
    name = 'Global\\FinalZeroGuardTest.' + uuid.uuid4().hex
    monkeypatch.setattr(install_guard, 'MUTEX_NAMES', (name,))
    guard = InstallationGuard()
    try:
        guard.acquire()
        descriptor = win32security.GetNamedSecurityInfo(
            name, win32security.SE_KERNEL_OBJECT, win32security.DACL_SECURITY_INFORMATION)
        acl = descriptor.GetSecurityDescriptorDacl()
        assert acl.GetAceCount() == 1
        _, mask, sid = acl.GetAce(0)
        assert mask == install_guard.SYNCHRONIZE
        assert win32security.ConvertSidToStringSid(sid) == 'S-1-1-0'
        guard.acquire()
        assert len(guard.handles) == 1, 'Acquiring twice must not leak handles.'
    finally:
        guard.close()


def test_migration_failure_reaches_visible_startup_error(monkeypatch, qt_app):
    from PySide6 import QtWidgets
    from final_zero import app
    shown = []
    monkeypatch.setattr(QtWidgets, 'QApplication', lambda args: qt_app)
    monkeypatch.setattr(QtWidgets.QMessageBox, 'critical', lambda *args: shown.append(args))
    def unavailable():
        raise OSError('Disk full while preparing the recovery profile')
    monkeypatch.setattr(app.brand, 'user_data_dir', unavailable)
    assert app._main([]) == 1
    assert shown and 'Disk full' in shown[0][2]
