"""Unit tests for receipt_bridge — App Paths discovery + out-of-process launch.

Pure logic, no tk. subprocess.Popen is always monkeypatched; no real process
is started and no GUI is opened.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import receipt_bridge


class FakeWinreg:
    HKEY_CURRENT_USER = "HKCU"
    HKEY_LOCAL_MACHINE = "HKLM"
    KEY_READ = 0

    # On Windows, match the real winreg hive constants so registry dict keys
    # align with what _app_paths_exe() reads from the monkeypatched module.
    if receipt_bridge.winreg is not None:
        HKEY_CURRENT_USER = receipt_bridge.winreg.HKEY_CURRENT_USER
        HKEY_LOCAL_MACHINE = receipt_bridge.winreg.HKEY_LOCAL_MACHINE

    def __init__(self, registry):
        self._registry = registry

    class _Key:
        def __init__(self, hive, subkey, registry):
            self._hive = hive
            self._subkey = subkey
            self._registry = registry

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def OpenKey(self, hive, subkey, reserved=0, access=0):
        return FakeWinreg._Key(hive, subkey, self._registry)

    def QueryValueEx(self, key, value_name):
        value = self._registry.get((key._hive, key._subkey), {}).get(value_name)
        if value is None:
            raise FileNotFoundError(f"value {value_name!r} not found")
        return value, 1  # value, type


def _capture_popen(monkeypatch):
    captured = {}

    def fake_popen(cmd, close_fds=None, **kw):
        captured["cmd"] = cmd
        captured["close_fds"] = close_fds
        return object()

    monkeypatch.setattr(receipt_bridge.subprocess, "Popen", fake_popen)
    return captured


class TestAppPathsDiscovery:
    def test_valid_hkcu_app_paths(self, monkeypatch, tmp_path):
        exe = tmp_path / "Receipt.exe"
        exe.write_text("stub", encoding="utf-8")
        reg = {
            (receipt_bridge.winreg.HKEY_CURRENT_USER, receipt_bridge.APP_PATHS_KEY): {
                "": str(exe)
            }
        }
        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg(reg))
        assert receipt_bridge.is_available() is True
        assert receipt_bridge._app_paths_exe() == exe

    def test_hklm_fallback_when_hkcu_missing(self, monkeypatch, tmp_path):
        exe = tmp_path / "Receipt.exe"
        exe.write_text("stub", encoding="utf-8")
        reg = {
            (receipt_bridge.winreg.HKEY_LOCAL_MACHINE, receipt_bridge.APP_PATHS_KEY): {
                "": (str(exe))
            }
        }
        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg(reg))
        assert receipt_bridge.is_available() is True
        assert receipt_bridge._app_paths_exe() == exe

    def test_hkcu_wins_over_hklm(self, monkeypatch, tmp_path):
        hkcu = tmp_path / "hkcu-Receipt.exe"
        hkcu.write_text("stub", encoding="utf-8")
        hklm = tmp_path / "hklm-Receipt.exe"
        hklm.write_text("stub", encoding="utf-8")
        reg = {
            (receipt_bridge.winreg.HKEY_CURRENT_USER, receipt_bridge.APP_PATHS_KEY): {
                "": (str(hkcu))
            },
            (receipt_bridge.winreg.HKEY_LOCAL_MACHINE, receipt_bridge.APP_PATHS_KEY): {
                "": (str(hklm))
            },
        }
        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg(reg))
        assert receipt_bridge._app_paths_exe() == hkcu

    def test_missing_installation(self, monkeypatch):
        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg({}))
        assert receipt_bridge.is_available() is False

    def test_stale_registered_path_falls_back(self, monkeypatch, tmp_path):
        missing = tmp_path / "missing-Receipt.exe"
        reg = {
            (receipt_bridge.winreg.HKEY_CURRENT_USER, receipt_bridge.APP_PATHS_KEY): {
                "": (str(missing))
            }
        }
        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg(reg))
        assert receipt_bridge.is_available() is False
        assert receipt_bridge._app_paths_exe() is None


class TestOpenReceipt:
    def test_missing_file_returns_error(self, tmp_path):
        ok, err = receipt_bridge.open_receipt(str(tmp_path / "nope.finalzero-receipt"))
        assert ok is False
        assert "not found" in err.lower()

    def test_unavailable_returns_error(self, monkeypatch, tmp_path):
        f = tmp_path / "receipt.finalzero-receipt"
        f.write_text("body", encoding="utf-8")
        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg({}))
        ok, err = receipt_bridge.open_receipt(str(f))
        assert ok is False
        assert "not installed" in err.lower()

    def test_stale_registration_returns_error(self, monkeypatch, tmp_path):
        f = tmp_path / "receipt.finalzero-receipt"
        f.write_text("body", encoding="utf-8")
        missing = tmp_path / "Receipt.exe"
        reg = {
            (receipt_bridge.winreg.HKEY_CURRENT_USER, receipt_bridge.APP_PATHS_KEY): {
                "": (str(missing))
            }
        }
        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg(reg))
        ok, err = receipt_bridge.open_receipt(str(f))
        assert ok is False
        assert "not installed" in err.lower()

    def test_successful_external_launch_with_exact_arguments(self, monkeypatch, tmp_path):
        f = tmp_path / "receipt.finalzero-receipt"
        f.write_text("body", encoding="utf-8")
        exe = tmp_path / "Receipt.exe"
        exe.write_text("stub", encoding="utf-8")
        reg = {
            (receipt_bridge.winreg.HKEY_CURRENT_USER, receipt_bridge.APP_PATHS_KEY): {
                "": (str(exe))
            }
        }
        captured = _capture_popen(monkeypatch)
        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg(reg))

        ok, err = receipt_bridge.open_receipt(str(f))
        assert ok is True
        assert err == ""
        assert captured["cmd"] == [str(exe), "--open-receipt", str(f.resolve())]

    def test_popen_failure_returns_error(self, monkeypatch, tmp_path):
        f = tmp_path / "receipt.finalzero-receipt"
        f.write_text("body", encoding="utf-8")
        exe = tmp_path / "Receipt.exe"
        exe.write_text("stub", encoding="utf-8")
        reg = {
            (receipt_bridge.winreg.HKEY_CURRENT_USER, receipt_bridge.APP_PATHS_KEY): {
                "": (str(exe))
            }
        }

        def boom(*a, **k):
            raise OSError("launch denied")

        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg(reg))
        monkeypatch.setattr(receipt_bridge.subprocess, "Popen", boom)
        ok, err = receipt_bridge.open_receipt(str(f))
        assert ok is False
        assert "could not start receipt" in err.lower()

    def test_internal_viewer_unchanged_when_receipt_absent(self, monkeypatch, tmp_path):
        f = tmp_path / "receipt.finalzero-receipt"
        f.write_text("body", encoding="utf-8")
        captured = _capture_popen(monkeypatch)
        monkeypatch.setattr(receipt_bridge, "winreg", FakeWinreg({}))
        ok, err = receipt_bridge.open_receipt(str(f))
        assert ok is False
        assert "not installed" in err.lower()
        assert captured == {}
