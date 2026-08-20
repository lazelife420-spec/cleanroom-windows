#!/usr/bin/env python3
"""Runtime destructive-review gate for Force Remove — disposable targets only.

This gate proves the safety semantics with actual (mocked) directory and
registry operations, not just source-string inspection. It exits 0 only when
every runtime assertion passes.
"""
from __future__ import annotations

import customtkinter as ctk
import inspect
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

EVIDENCE = Path(r'C:\Users\DevUser\cleanroom-proofs\ui-uninstaller-slice-3')
if EVIDENCE.exists():
    sys.path.insert(0, str(EVIDENCE))

os.environ['CLEANROOM_DISABLE_ANIMATIONS'] = '1'

import uninstaller


failures = 0
hard_failures = 0


def _ok(label: str) -> None:
    print(f'[x] {label}')


def _fail(label: str, detail: str = '') -> None:
    global failures
    msg = f'[ ] {label}'
    if detail:
        msg += f' — {detail}'
    print(msg)
    failures += 1


def _hard_fail(label: str, detail: str = '') -> None:
    global hard_failures
    msg = f'[HARD FAIL] {label}'
    if detail:
        msg += f' — {detail}'
    print(msg)
    hard_failures += 1


def pump(app, cond, timeout=15.0):
    """Process Tk events until cond() is true or timeout expires."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        app.update()
        app.update_idletasks()
        time.sleep(0.01)
        if cond():
            return True
    return False


def _backend_force_remove_event_order():
    events = []

    def track_export(full_key, out_file):
        events.append(('export', full_key))
        Path(out_file).write_text('Windows Registry Editor Version 5.00\n', encoding='utf-8')
        return True

    def track_delete(full_key):
        events.append(('delete', full_key))
        return True

    return events, track_export, track_delete


def backend_tests():
    global failures, hard_failures

    gate_root = Path(tempfile.mkdtemp(prefix='cleanroom-force-remove-gate-'))
    live_decoy = gate_root / 'live-decoy-must-survive.txt'
    live_decoy.write_text('never touch', encoding='utf-8')

    install_dir = gate_root / 'FakeAppSuite'
    install_dir.mkdir()
    (install_dir / 'app.dll').write_bytes(b'fake-app-data')

    leftover_dir = gate_root / 'FakeAppSuite-Profiles'
    leftover_dir.mkdir()
    (leftover_dir / 'cache.bin').write_bytes(b'cache')

    decoy_dir = gate_root / 'DecoyApp'
    decoy_dir.mkdir()
    (decoy_dir / 'decoy.dll').write_bytes(b'decoy')

    archive_dir = gate_root / 'archive'
    archive_dir.mkdir()
    log_path = gate_root / 'cleanup_log.json'

    entry = {
        'name': 'FakeApp Suite GateTest',
        'version': '9.9.9',
        'publisher': 'Gate Test Co',
        'install_location': str(install_dir),
        'hive': 'HKEY_CURRENT_USER',
        'key': r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
        'subkey': 'FakeAppGateTest_is1',
        'uninstall_string': '',
        'quiet_uninstall_string': '',
    }

    # 1. Conservative matching excludes decoy but includes legitimate product dirs.
    candidates = ['FakeAppSuite', 'FakeAppSuite-Profiles', 'DecoyApp', 'GateTestCo']
    matched = uninstaller.match_leftover_dirs(entry['name'], candidates, publisher=entry['publisher'])
    if 'FakeAppSuite' in matched and 'FakeAppSuite-Profiles' in matched and 'DecoyApp' not in matched and 'GateTestCo' not in matched:
        _ok('Conservative matching excludes decoys and vendor-only names')
    else:
        _fail('Conservative matching excludes decoys and vendor-only names', str(matched))

    # 2. Protected registry keys are excluded.
    reg_matched = uninstaller.match_registry_keys('FooData', ['Microsoft', 'FooData'], publisher='')
    if 'FooData' in reg_matched and 'Microsoft' not in reg_matched:
        _ok('Protected registry keys remain excluded')
    else:
        _fail('Protected registry keys remain excluded', str(reg_matched))

    # 3. Selecting one directory archives only that directory; decoy survives.
    events, track_export, track_delete = _backend_force_remove_event_order()
    chosen_dirs = [str(leftover_dir)]
    chosen_keys = []
    result = uninstaller.force_remove(
        entry, archive_dir, str(log_path),
        chosen_dirs=chosen_dirs, chosen_keys=chosen_keys,
        export_fn=track_export, delete_fn=track_delete,
    )
    archived = archive_dir / 'uninstall_leftovers' / leftover_dir.name
    if not leftover_dir.exists() and archived.exists():
        _ok('Selected leftover directory is archived before deletion')
    else:
        _hard_fail('Selected leftover directory is not archived', f'src exists={leftover_dir.exists()} archived={archived.exists()}')
    if decoy_dir.exists():
        _ok('Decoy directory survives when not selected')
    else:
        _hard_fail('Decoy directory was removed', str(decoy_dir))
    if live_decoy.exists() and live_decoy.read_text(encoding='utf-8') == 'never touch':
        _ok('No unrelated paths are touched')
    else:
        _hard_fail('Unrelated live path touched', str(live_decoy))

    # 4. Selecting one registry key exports before delete.
    events, track_export, track_delete = _backend_force_remove_event_order()
    reg_key = r'HKEY_CURRENT_USER\Software\FakeAppSuite'
    uninstaller.force_remove(
        entry, archive_dir, str(log_path),
        chosen_dirs=[], chosen_keys=[reg_key],
        export_fn=track_export, delete_fn=track_delete,
    )
    export_idx = next((i for i, e in enumerate(events) if e[0] == 'export'), None)
    delete_idx = next((i for i, e in enumerate(events) if e[0] == 'delete'), None)
    if export_idx is not None and delete_idx is not None and export_idx < delete_idx:
        _ok('Registry export is created before registry deletion')
    else:
        _hard_fail('Registry key removed before export', f'events={events}')

    # 5. Force Remove with no optional targets removes only the Programs-list entry.
    removed_keys = []
    removed_entries = []

    def fake_remove_uninstall_entry(e, *args, **kwargs):
        removed_entries.append(e['name'])
        return {'src': f"REGISTRY::{uninstaller.uninstall_key_path(e)}", 'dest': 'x'}

    def fake_archive_leftovers(paths, *args, **kwargs):
        return [{'src': p, 'dest': p} for p in paths]

    def fake_archive_registry_leftovers(keys, *args, **kwargs):
        return [{'src': f'REGISTRY::{k}', 'dest': k} for k in keys]

    orig_archive_leftovers = uninstaller.archive_leftovers
    orig_archive_registry = uninstaller.archive_registry_leftovers
    orig_remove_entry = uninstaller.remove_uninstall_entry
    uninstaller.archive_leftovers = fake_archive_leftovers
    uninstaller.archive_registry_leftovers = fake_archive_registry_leftovers
    uninstaller.remove_uninstall_entry = fake_remove_uninstall_entry
    try:
        result = uninstaller.force_remove(
            entry, archive_dir, str(log_path),
            chosen_dirs=[], chosen_keys=[], remove_list_entry=True,
        )
        if removed_entries == [entry['name']] and result['folders'] == [] and result['registry'] == [] and result['list_entry']:
            _ok('Force Remove with no optional targets removes only the Programs-list entry')
        else:
            _fail('Force Remove with no optional targets removes only the Programs-list entry', str(result))
    finally:
        uninstaller.archive_leftovers = orig_archive_leftovers
        uninstaller.archive_registry_leftovers = orig_archive_registry
        uninstaller.remove_uninstall_entry = orig_remove_entry

    # 6. Scan Leftovers with no targets performs no operation.
    def no_op_archive(*args, **kwargs):
        return []

    uninstaller.archive_leftovers = no_op_archive
    uninstaller.archive_registry_leftovers = no_op_archive
    try:
        result = uninstaller.force_remove(
            entry, archive_dir, str(log_path),
            chosen_dirs=[], chosen_keys=[], remove_list_entry=False,
        )
        if result['folders'] == [] and result['registry'] == [] and result['list_entry'] is None:
            _ok('Scan Leftovers with no targets performs no operation')
        else:
            _fail('Scan Leftovers with no targets performs no operation', str(result))
    finally:
        uninstaller.archive_leftovers = orig_archive_leftovers
        uninstaller.archive_registry_leftovers = orig_archive_registry


def gui_tests():
    global failures, hard_failures

    try:
        from uninstaller_evidence_suite import make_app, destroy_app, populate_and_select
        from ui.product_dialogs import CleanroomModal
        from ui import ctk_theme
        from tkinter import messagebox
        import customtkinter as ctk
        import startup_manager_gui as gui
    except Exception as exc:
        _fail('GUI runtime gate could not import evidence harness', str(exc))
        return

    app, tmp = make_app(scale=1.0, theme='light')
    try:
        import uninstaller as uninstaller_module

        recorder = {'calls': []}
        orig_force_remove = uninstaller_module.force_remove

        def recording_force_remove(entry, archive_dir, log_file, *, chosen_dirs=None, chosen_keys=None, remove_list_entry=True, **kw):
            recorder['calls'].append({
                'chosen_dirs': list(chosen_dirs or []),
                'chosen_keys': list(chosen_keys or []),
                'remove_list_entry': remove_list_entry,
            })
            return {'folders': [], 'registry': [], 'list_entry': None}

        uninstaller_module.force_remove = recording_force_remove

        entry = {
            'name': 'FakeApp Suite GateTest',
            'version': '9.9.9',
            'publisher': 'Gate Test Co',
            'install_location': r'C:\Program Files\FakeAppSuite',
            'hive': 'HKEY_CURRENT_USER',
            'key': r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall',
            'subkey': 'FakeAppGateTest_is1',
            'uninstall_string': '',
            'quiet_uninstall_string': '',
        }

        mock_dirs = [
            r'C:\Program Files\FakeAppSuite',
            r'C:\ProgramData\FakeAppSuite-Profiles',
            r'C:\Program Files\DecoyApp',
        ]
        mock_keys = [
            r'HKEY_CURRENT_USER\Software\FakeAppSuite',
            r'HKEY_CURRENT_USER\Software\DecoyApp',
        ]

        def find_modal(title_substring):
            deadline = time.time() + 3.0
            while time.time() < deadline:
                app.update()
                time.sleep(0.05)
                for w in app.winfo_children():
                    if isinstance(w, (tk.Toplevel, ctk.CTkToplevel)) and w.winfo_exists():
                        if title_substring in str(w.title()):
                            return w
            return None

        def get_check_vars_and_button(toplevel):
            """Return (list of BooleanVar, action_button) from a CleanroomModal."""
            target = toplevel
            if hasattr(toplevel, 'win') and isinstance(toplevel.win, (tk.Toplevel, ctk.CTkToplevel)):
                target = toplevel.win
            check_vars = []
            _collect_checkbuttons(target, check_vars)
            btn = _find_action_button(target)
            return check_vars, btn

        def _contains_text(root, text):
            for child in root.winfo_children():
                try:
                    if text in str(child.cget('text')):
                        return True
                except Exception:
                    pass
                if _contains_text(child, text):
                    return True
            return False

        # ---- Scan Leftovers mode ----
        app._show_leftover_dialog(entry, mock_dirs, mock_keys, force_remove=False)
        dlg = find_modal('Leftovers')
        if not dlg:
            _hard_fail('Scan Leftovers dialog did not appear')
            return
        check_vars, action_btn = get_check_vars_and_button(dlg)
        if not check_vars:
            _fail('Could not enumerate Scan Leftovers checkboxes')
        if all(not v.get() for v in check_vars):
            _ok('Scan Leftovers: every optional target starts unchecked')
        else:
            _fail('Scan Leftovers: optional targets did not start unchecked')

        disclosure = _contains_text(dlg, 'Programs-list')
        if not disclosure:
            _ok('Scan Leftovers: no Programs-list entry removal disclosure')
        else:
            _fail('Scan Leftovers: should not show Programs-list entry disclosure')

        initial_text = action_btn.cget('text') if action_btn else ''
        if initial_text == 'Archive selected targets':
            _ok('Scan Leftovers: action label is Archive selected targets')
        else:
            _fail('Scan Leftovers: action label', initial_text)

        if check_vars:
            check_vars[0].set(True)
            app.update()
            text_after = action_btn.cget('text') if action_btn else ''
            if text_after == 'Archive selected targets':
                _ok('Scan Leftovers: label stays Archive selected targets with one target selected')
            else:
                _fail('Scan Leftovers: label changed unexpectedly', text_after)

        # Cancel final checklist; no operation should be recorded.
        recorder['calls'].clear()
        dlg.destroy()
        pump(app, lambda: not find_modal('Leftovers'))
        if not recorder['calls']:
            _ok('Scan Leftovers: cancel performs no operation')
        else:
            _fail('Scan Leftovers: cancel recorded operation', str(recorder['calls']))

        # ---- Force Remove mode ----
        recorder['calls'].clear()
        app._show_leftover_dialog(entry, mock_dirs, mock_keys, force_remove=True)
        dlg = find_modal('Force removal')
        if not dlg:
            _hard_fail('Force Remove dialog did not appear')
            return
        check_vars, action_btn = get_check_vars_and_button(dlg)
        if not check_vars:
            _fail('Could not enumerate Force Remove checkboxes')
        if all(not v.get() for v in check_vars):
            _ok('Force Remove: every optional target starts unchecked')
        else:
            _fail('Force Remove: optional targets did not start unchecked')

        disclosure = _contains_text(dlg, 'Programs-list')
        if disclosure:
            _ok('Force Remove: Programs-list entry disclosure is visible')
        else:
            _fail('Force Remove: Programs-list entry disclosure missing')

        initial_text = action_btn.cget('text') if action_btn else ''
        if initial_text == 'Remove program entry':
            _ok('Force Remove: zero-target action label is Remove program entry')
        else:
            _fail('Force Remove: zero-target action label', initial_text)

        if check_vars:
            # select one directory
            check_vars[0].set(True)
            app.update()
            text_after = action_btn.cget('text') if action_btn else ''
            if text_after == 'Archive selected targets and remove entry':
                _ok('Force Remove: one-dir action label is Archive selected targets and remove entry')
            else:
                _fail('Force Remove: one-dir action label', text_after)

            # click action button and verify only selected dir + list_entry
            action_btn.invoke()
            pump(app, lambda: len(recorder['calls']) > 0, timeout=5.0)
            if recorder['calls']:
                call = recorder['calls'][0]
                selected_dirs = call['chosen_dirs']
                if selected_dirs == [mock_dirs[0]] and call['remove_list_entry'] is True:
                    _ok('Force Remove: selecting one dir archives only that dir and removes entry')
                else:
                    _fail('Force Remove: selecting one dir archived wrong targets', str(call))
            else:
                _fail('Force Remove: action button did not trigger force_remove')

        # close any summary modal
        summary = find_modal('Force remove') or find_modal('Leftovers')
        if summary:
            summary.destroy()
            pump(app, lambda: not (find_modal('Force remove') or find_modal('Leftovers')))

        # ---- Initial confirmation cancellation ----
        recorder['calls'].clear()
        orig_askyesno = messagebox.askyesno
        messagebox.askyesno = lambda *a, **k: False
        try:
            app.force_remove_selected()
            if not recorder['calls']:
                _ok('Force Remove: cancelling initial confirmation performs no operation')
            else:
                _fail('Force Remove: initial cancellation recorded operation', str(recorder['calls']))
        finally:
            messagebox.askyesno = orig_askyesno

        uninstaller_module.force_remove = orig_force_remove
        destroy_app(app, tmp)
    except Exception as exc:
        _hard_fail('GUI runtime gate raised exception', f'{exc}\n{sys.exc_info()[2]}')


class TkVarProxy:
    def __init__(self, tk, name):
        self.tk = tk
        self.name = name

    def get(self):
        try:
            return bool(self.tk.getboolean(self.tk.getvar(self.name)))
        except Exception:
            return False

    def set(self, value):
        self.tk.setvar(self.name, bool(value))


def _collect_checkbuttons(w, out):
    try:
        children = w.winfo_children()
    except Exception:
        return
    for child in children:
        try:
            if child.winfo_class() == 'TCheckbutton':
                var_name = child.cget('variable')
                if var_name:
                    out.append(TkVarProxy(child, var_name))
        except Exception:
            pass
        _collect_checkbuttons(child, out)


def _find_action_button(w):
    try:
        children = w.winfo_children()
    except Exception:
        return None
    for child in children:
        if isinstance(child, ctk.CTkButton):
            try:
                if child.cget('text') != 'Cancel':
                    return child
            except Exception:
                pass
        found = _find_action_button(child)
        if found:
            return found
    return None


def no_network_or_telemetry():
    uninst_src = (ROOT / 'uninstaller.py').read_text(encoding='utf-8')
    banned = ('requests.', 'urllib.', 'http://', 'https://', 'telemetry', 'analytics')
    gui_src = ''
    import startup_manager_gui as gui_module
    gui_src = inspect.getsource(gui_module.StartupManagerGUI.force_remove_selected)
    gui_src += inspect.getsource(gui_module.StartupManagerGUI._show_leftover_dialog)
    hits = [b for b in banned if b in uninst_src.lower()]
    hits += [b for b in banned if b in gui_src.lower()]
    if not hits:
        _ok('No network/API/telemetry behavior')
    else:
        _hard_fail('Any network/API/telemetry behavior appears', str(hits))


def main() -> int:
    backend_tests()
    no_network_or_telemetry()
    gui_tests()

    print()
    total = failures + hard_failures
    if hard_failures:
        print(f'FORCE REMOVE MANUAL GATE: HARD FAIL ({hard_failures} hard, {failures} soft, {total} total)')
        return 1
    if failures:
        print(f'FORCE REMOVE MANUAL GATE: FAIL ({failures} checklist item(s), {total} total)')
        return 1
    print('FORCE REMOVE MANUAL GATE: PASS (all runtime assertions passed)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
