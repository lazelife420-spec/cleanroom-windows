"""Tests for delete_safety guards."""
from pathlib import Path

import pytest

from delete_safety import filter_deletable_paths, is_protected_path


def test_is_protected_path_rejects_windows_system():
    assert is_protected_path(r'C:\Windows\System32\foo.dll') is True


def test_is_protected_path_rejects_program_files():
    assert is_protected_path(r'C:\Program Files\SomeApp\app.exe') is True


def test_is_protected_path_rejects_drive_root():
    assert is_protected_path('C:\\\\') is True


def test_is_protected_path_accepts_user_download():
    assert is_protected_path(r'C:\Users\Alice\Downloads\setup.exe') is False


def test_filter_deletable_paths_splits_safe_and_unsafe():
    items = [
        {'path': r'C:\Users\Alice\Downloads\setup.exe'},
        {'path': r'C:\Windows\System32\kernel32.dll'},
        {'path': r'C:\Users\Alice\Documents\notes.txt'},
    ]
    safe, unsafe = filter_deletable_paths(items)
    assert len(safe) == 2
    assert len(unsafe) == 1
    assert unsafe[0]['path'].endswith('kernel32.dll')


def test_empty_path_is_protected():
    assert is_protected_path('') is True


def test_filter_deletable_paths_keeps_order_for_safe():
    items = [
        {'path': r'C:\Users\X\a.txt'},
        {'path': r'C:\Users\X\b.txt'},
    ]
    safe, unsafe = filter_deletable_paths(items)
    assert safe == items
    assert unsafe == []
