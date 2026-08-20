#!/usr/bin/env python3
"""Pre-merge UI gates: scaling/layout checks for CustomTkinter shell.

Run on ui/local-only-polish before merging PR #6:
  python scripts/ui_merge_gates.py
  python scripts/ui_merge_gates.py --packaged dist/Cleanroom/Cleanroom.exe
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

GEOMETRIES = (
    (1080, 700, '1080x700-default'),
    (1050, 680, '1050x680'),
    (920, 580, '920x580-min'),
    (1920, 1080, '1920x1080-ultrawide'),
)

TAB_ACTION_CHECKS = (
    (1, 'activity', (
        ('trust_band_lbl', 'Custody Trust band'),
        ('act_refresh_btn', 'Refresh'),
    )),
    (2, 'startup', (
        ('cat_all', 'All'),
        ('refresh_btn', 'Refresh'),
    )),
    (3, 'cleaner', (
        ('scan_btn', 'Scan Now'),
        ('apply_clean_btn', 'Archive & Clean'),
        ('cleanup_status_hero', 'Review status (Clean Files hero)'),
    )),
    (4, 'uninstaller', (
        ('uninst_uninstall_btn', 'Uninstall'),
    )),
    (5, 'restore', (
        ('reload_restore_btn', 'Reload Log'),
        ('restore_selected_btn', 'Restore Selected'),
    )),
    (6, 'archive', (
        ('delete_archive_btn', 'Delete from Archive'),
    )),
    (7, 'settings', (
        ('_settings_shell_btn', 'Context Menu Editor'),
        ('save_settings_btn', 'Save Settings'),
    )),
)

HEADER_CHECKS = (
    ('_hdr_settings_btn', 'Settings'),
    ('_hdr_more_btn', 'More'),
)

SIDEBAR_CHECKS = (
    ('_sidebar_explorer_btn', 'Explorer Menus'),
)

HOME_ACTION_CHECKS = (
    ('dashboard_primary_btn', 'Scan Now'),
    ('_hdr_more_btn', 'More'),
)

TOOLBAR_LABELS = (
    ('tb_scan', 'Scan'),
    ('tb_preview', 'Preview'),
    ('tb_apply', 'Archive'),
    ('tb_restore', 'Restore'),
)


def _fail(msg: str) -> None:
    print(f'FAIL: {msg}', file=sys.stderr)


def _ok(msg: str) -> None:
    print(f'OK: {msg}')


def _widget_ok(widget, name: str, min_w: int = 24, min_h: int = 14) -> list[str]:
    if widget is None:
        return [f'{name} missing']
    if not getattr(widget, 'winfo_exists', lambda: False)():
        return [f'{name} no longer exists']
    widget.update_idletasks()
    if not widget.winfo_ismapped():
        return [f'{name} not mapped']
    w, h = widget.winfo_width(), widget.winfo_height()
    if w < min_w or h < min_h:
        return [f'{name} too small ({w}x{h})']
    return []


def _wait_for_widget_ready(widget, app, name: str, min_w: int = 24, min_h: int = 14, timeout: float = 1.0) -> list[str]:
    start = time.perf_counter()
    while time.perf_counter() - start < timeout:
        issues = _widget_ok(widget, name, min_w, min_h)
        if not issues:
            return []
        if app is not None:
            app.update_idletasks()
            app.update()
        time.sleep(0.02)
    return issues


def _navigate_to_tab_and_wait(app, tab_idx: int, timeout: float = 1.0) -> list[str]:
    try:
        if hasattr(app, '_navigate_to_tab'):
            app._navigate_to_tab(tab_idx)
        else:
            app.tab_control.select(tab_idx)
        app.update_idletasks()
        app.update()
        start = time.perf_counter()
        while time.perf_counter() - start < timeout:
            try:
                if app.tab_control.index('current') == tab_idx:
                    break
            except Exception:
                pass
            app.update()
            time.sleep(0.02)
        return []
    except Exception as exc:
        return [f'tab {tab_idx} navigation error: {exc}']


def _widget_in_viewport(widget, root, name: str, margin: int = 6) -> list[str]:
    if widget is None:
        return [f'{name} missing']
    if not getattr(widget, 'winfo_exists', lambda: False)():
        return [f'{name} no longer exists']
    try:
        widget.update_idletasks()
        root.update_idletasks()
        if not widget.winfo_ismapped():
            return [f'{name} not mapped']
        wx, wy = widget.winfo_rootx(), widget.winfo_rooty()
        ww, wh = widget.winfo_width(), widget.winfo_height()
        rx, ry = root.winfo_rootx(), root.winfo_rooty()
        rw, rh = root.winfo_width(), root.winfo_height()
        if ww < 8 or wh < 8:
            return [f'{name} not laid out ({ww}x{wh})']
        if wx + ww < rx + margin or wy + wh < ry + margin:
            return [f'{name} clipped off-screen (pos {wx},{wy})']
        if wx > rx + rw - margin or wy > ry + rh - margin:
            return [f'{name} outside window bounds']
    except Exception as exc:
        return [f'{name} viewport check error: {exc}']
    return []


def _find_text_in_tree(widget, needle: str) -> bool:
    try:
        if hasattr(widget, 'cget'):
            text = str(widget.cget('text'))
            if needle in text:
                return True
    except Exception:
        pass
    for child in widget.winfo_children():
        if _find_text_in_tree(child, needle):
            return True
    return False


def check_layout(app, width: int, height: int, label: str, *, check_settings: bool = False) -> list[str]:
    """Return list of layout failures at the given window size."""
    sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
    x = max(0, (sw - width) // 2)
    y = max(0, (sh - height) // 2)
    app.geometry(f'{width}x{height}+{x}+{y}')
    app.update_idletasks()
    app.update()
    if hasattr(app, '_update_responsive_layout'):
        app._update_responsive_layout()
    app.update_idletasks()
    app.update()

    issues: list[str] = []
    issues.extend(_navigate_to_tab_and_wait(app, 0))

    for attr, name in HOME_ACTION_CHECKS:
        widget = getattr(app, attr, None)
        if widget is None:
            issues.append(f'{label}/home missing {attr}')
            continue
        issues.extend(_wait_for_widget_ready(widget, app, f'{label}/{name}'))
        issues.extend(_widget_in_viewport(widget, app, f'{label}/{name}'))

    # Review/health status surface has moved from the old Review tab to the
    # Home hero. Verify the current user-facing status and detail.
    for attr, name in (('dashboard_status_lbl', 'Review status (Home hero)'), ('dashboard_msg_lbl', 'Review status detail')):
        widget = getattr(app, attr, None)
        if widget is None:
            issues.append(f'{label}/home missing {attr}')
            continue
        issues.extend(_wait_for_widget_ready(widget, app, f'{label}/{name}', min_w=40, min_h=12))

    issues.extend(_widget_in_viewport(app.dashboard_primary_btn, app, f'{label}/Scan Now hero'))

    for attr, name in HEADER_CHECKS:
        widget = getattr(app, attr, None)
        if widget is None:
            issues.append(f'{label}/header missing {attr}')
            continue
        issues.extend(_wait_for_widget_ready(widget, app, f'{label}/header/{name}', 28, 24))
        issues.extend(_widget_in_viewport(widget, app, f'{label}/header/{name}'))

    if not _find_text_in_tree(app, 'Preview'):
        issues.append(f'{label}/proof-flow or Preview Receipt text missing')
    if not _find_text_in_tree(app, 'Archive-first mode is ON'):
        if not _find_text_in_tree(app, 'Archive-first ON'):
            issues.append(f'{label}/archive-first proof text missing')

    for attr, name in SIDEBAR_CHECKS:
        widget = getattr(app, attr, None)
        if widget is None:
            issues.append(f'{label}/sidebar missing {attr}')
            continue
        if not widget.winfo_ismapped() and attr == '_sidebar_explorer_btn':
            if hasattr(app, '_expand_sidebar_tools'):
                app._expand_sidebar_tools()
                app.update_idletasks()
        issues.extend(_wait_for_widget_ready(widget, app, f'{label}/sidebar/{name}', 80, 20))
        if attr != '_sidebar_explorer_btn':
            issues.extend(_widget_in_viewport(widget, app, f'{label}/sidebar/{name}'))

    for tab_idx, tab_name, buttons in TAB_ACTION_CHECKS:
        nav_issues = _navigate_to_tab_and_wait(app, tab_idx)
        if nav_issues:
            issues.extend(nav_issues)
            continue
        app.update_idletasks()
        app.update()
        if tab_idx == 7 and hasattr(app, '_select_settings_section'):
            app._select_settings_section('Explorer')
            app.update_idletasks()
            app.update()
        if tab_idx == 6:
            if hasattr(app, 'delete_archive_btn') and app.delete_archive_btn.winfo_ismapped():
                # We expect the button to be unmapped initially if no selection/empty
                if not hasattr(app, 'archive_tree') or not app.archive_tree.selection():
                    issues.append(f'{label}/archive/Delete from Archive should be hidden in empty state')
            if hasattr(app, 'archive_tree'):
                if not app.archive_tree.exists('mock_item'):
                    app.archive_tree.insert('', 'end', iid='mock_item', text='mock_archive.zip')
                if hasattr(app, '_sync_archive_view'):
                    app._sync_archive_view()
                if hasattr(app, '_on_archive_select'):
                    app.archive_tree.selection_set('mock_item')
                    app._on_archive_select()
                app.update_idletasks()
                app.update()
        for attr, btn_name in buttons:
            widget = getattr(app, attr, None)
            if widget is None:
                issues.append(f'{label}/{tab_name} missing {attr}')
                continue
            issues.extend(_wait_for_widget_ready(widget, app, f'{label}/{tab_name}/{btn_name}'))
            issues.extend(_widget_in_viewport(widget, app, f'{label}/{tab_name}/{btn_name}'))

    _navigate_to_tab_and_wait(app, 0)

    if check_settings:
        nav_issues = _navigate_to_tab_and_wait(app, 7)
        if not nav_issues:
            app.update_idletasks()
            app.update()
            if hasattr(app, '_select_settings_section'):
                app._select_settings_section('Explorer')
                app.update_idletasks()
                app.update()
            if not _find_text_in_tree(app, 'local-only'):
                issues.append(f'{label}/Settings local-only text missing')
            shell_btn = getattr(app, '_settings_shell_btn', None)
            if shell_btn is None:
                issues.append(f'{label}/Settings missing context menu editor button')
            else:
                issues.extend(_wait_for_widget_ready(shell_btn, app, f'{label}/Settings/Context Menu Editor', 80, 20))
                issues.extend(_widget_in_viewport(shell_btn, app, f'{label}/Settings/Context Menu Editor'))
            save_btn = getattr(app, 'save_settings_btn', None)
            if save_btn is not None:
                issues.extend(_widget_in_viewport(save_btn, app, f'{label}/Settings/Save Settings'))
            scroll = getattr(app, '_settings_scroll', None)
            if scroll is not None and save_btn is not None:
                try:
                    scroll.update_idletasks()
                    save_btn.update_idletasks()
                    if scroll.winfo_ismapped() and save_btn.winfo_ismapped():
                        scroll_bottom = scroll.winfo_rooty() + scroll.winfo_height()
                        save_top = save_btn.winfo_rooty()
                        if scroll_bottom > save_top + 2:
                            issues.append(
                                f'{label}/Settings scroll region overlaps footer '
                                f'(scroll bottom {scroll_bottom}, footer top {save_top})')
                except Exception as exc:
                    issues.append(f'{label}/Settings footer overlap check error: {exc}')

    return issues


def _disable_tray_init(gui_module):
    """Layout gates: tray is tested elsewhere; skip init for reliable teardown."""
    gui_module.StartupManagerGUI._init_tray = lambda self, attempt=0: None


def run_scaling_gates(tk_scaling: float = 1.0) -> int:
    from tkinter import messagebox

    import startup_manager_gui as gui_module

    profile = Path(tempfile.mkdtemp(prefix='cleanroom-gate-'))
    local = profile / 'LocalAppData'
    local.mkdir()
    os.environ['LOCALAPPDATA'] = str(local)
    os.environ['CLEANROOM_DISABLE_ANIMATIONS'] = '1'
    for fn in ('showinfo', 'showwarning', 'showerror', 'askyesno'):
        setattr(messagebox, fn, lambda *a, **k: True if fn == 'askyesno' else None)
    _disable_tray_init(gui_module)

    app = gui_module.StartupManagerGUI()
    app.update_idletasks()
    app._finish_launch_sequence()
    if tk_scaling != 1.0:
        app.tk.call('tk', 'scaling', tk_scaling)
    all_issues: list[str] = []
    try:
        for w, h, label in GEOMETRIES:
            issues = check_layout(app, w, h, label, check_settings=True)
            if issues:
                all_issues.extend(issues)
                for i in issues:
                    _fail(i)
            else:
                _ok(f'Layout gate passed at {label}')

        if tk_scaling != 1.0:
            label = f'150pct-tk-scaling-{tk_scaling}'
            issues = check_layout(app, 1080, 700, label, check_settings=True)
            if issues:
                all_issues.extend(issues)
                for i in issues:
                    _fail(i)
            else:
                _ok(f'150% tk scaling layout gate passed at 1080x700 (scaling={tk_scaling})')
    finally:
        if hasattr(app, '_shutdown_app'):
            app._shutdown_app(reason='ui-merge-gate')
        else:
            from ui.tray import shutdown_all_trays
            shutdown_all_trays()
            try:
                app.destroy()
            except Exception:
                pass
        try:
            shutil.rmtree(str(profile), ignore_errors=True)
        except Exception:
            pass

    if all_issues:
        print(f'\nScaling gate FAILED ({len(all_issues)} issue(s))', file=sys.stderr)
        return 1
    scale_note = f', tk scaling={tk_scaling}' if tk_scaling != 1.0 else ''
    geom_list = ', '.join(label for _, _, label in GEOMETRIES)
    print(f'\nScaling gate PASSED (4/4 geometries: {geom_list}{scale_note})')
    return 0


def _receipt_paths(receipts_dir: Path) -> set[Path]:
    """Return all current receipt files (.cleanroom-receipt and legacy .txt)."""
    if not receipts_dir.is_dir():
        return set()
    paths: set[Path] = set()
    for pattern in ('*.cleanroom-receipt', '*.txt'):
        paths.update(receipts_dir.glob(pattern))
    return paths


def _find_new_receipts(receipts_dir: Path, pre_mtimes: dict[Path, float]) -> list[Path]:
    """Return receipts created or overwritten during this run, newest first."""
    new = [
        p for p in _receipt_paths(receipts_dir)
        if p not in pre_mtimes or p.stat().st_mtime > pre_mtimes[p]
    ]
    new.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return new


def run_packaged_smoke(exe: Path, seconds: float = 8.0) -> int:
    if not exe.is_file():
        _fail(f'Packaged EXE not found: {exe}')
        return 1

    profile = Path(tempfile.mkdtemp(prefix='cleanroom-gate-'))
    try:
        local = profile / 'LocalAppData'
        local.mkdir()
        cleanroom = local / 'Cleanroom'
        env = os.environ.copy()
        env['LOCALAPPDATA'] = str(local)

        _ok(f'Fresh profile LOCALAPPDATA={local}')
        proc = subprocess.Popen(
            [str(exe)],
            cwd=str(exe.parent),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(seconds)
        code = proc.poll()
        if code is not None:
            _fail(f'Packaged EXE exited early with code {code}')
            return 1
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

        if cleanroom.exists():
            _ok(f'Cleanroom data dir created: {cleanroom}')
        else:
            _ok('No data dir yet (OK if first launch made no writes)')

        internal = exe.parent / '_internal' / 'customtkinter'
        if internal.is_dir():
            _ok('customtkinter assets present in _internal')
        else:
            _fail('customtkinter _internal folder missing')
            return 1

        print('\nPackaged smoke PASSED (fresh LOCALAPPDATA, CTk assets present)')
        print('NOTE: Full clean-machine installer test still required manually.')
        return 0
    except Exception as exc:
        _fail(f'Packaged smoke exception on profile {profile}: {exc}')
        return 1
    finally:
        _ok(f'Removing packaged smoke profile: {profile}')
        try:
            shutil.rmtree(str(profile), ignore_errors=True)
        except Exception:
            pass


def run_headless_proof(exe: Path, profile_local: Path | None = None, timeout: float = 120.0) -> int:
    """Run --headless-clean from installed EXE and prove a fresh receipt is written.

    Supports current ``*.cleanroom-receipt`` files and legacy ``*.txt`` receipts.
    Rejects pre-existing receipts as proof of the current invocation.
    """
    if profile_local is None:
        profile_base = Path(tempfile.mkdtemp(prefix='cleanroom-gate-'))
        profile_local = profile_base / 'LocalAppData'
        profile_local.mkdir(parents=True, exist_ok=True)
        own_profile = profile_base
    else:
        own_profile = None

    try:
        sandbox = profile_local / 'sandbox_run'
        scan = sandbox / 'scan'
        archive = sandbox / 'archive'
        log_path = sandbox / 'cleanup_log.json'
        scan.mkdir(parents=True, exist_ok=True)
        old = scan / 'gate_test.zip'
        old.write_text('sandbox payload', encoding='utf-8')
        old_ts = time.time() - 45 * 86400
        os.utime(old, (old_ts, old_ts))

        cfg = sandbox / 'config.yaml'
        cfg.write_text(
            f'paths:\n  - {scan}\n'
            'age_days:\n  temp: 7\n  installers: 30\n'
            'size_threshold_mb: 200\n'
            "extensions_archive: ['.zip']\n"
            'exclude_patterns: []\nwhitelist: []\n'
            f'archive_dir: {archive}\n'
            f'log_file: {log_path}\n'
            'confirm_threshold_bytes: 99999999999999\n',
            encoding='utf-8',
        )

        env = os.environ.copy()
        env['LOCALAPPDATA'] = str(profile_local)
        env['PATH'] = os.environ.get('SystemRoot', r'C:\Windows') + r'\System32'

        receipts_dir = profile_local / 'Cleanroom' / 'receipts'
        pre_mtimes = {p: p.stat().st_mtime for p in _receipt_paths(receipts_dir)}

        proc = subprocess.run(
            [str(exe), '--headless-clean', '--config', str(cfg)],
            cwd=str(exe.parent),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if proc.returncode != 0:
            _fail(f'headless-clean exit {proc.returncode}: {proc.stderr[-500:] if proc.stderr else proc.stdout[-500:]}')
            return 1
        _ok('Installed EXE --headless-clean completed')

        if not log_path.is_file():
            _fail('cleanup_log.json not created after headless clean')
            return 1
        _ok('Archive log written (Archive & Clean path)')

        if not receipts_dir.is_dir():
            _fail(f'Receipts directory not created: {receipts_dir}')
            return 1

        new_receipts = _find_new_receipts(receipts_dir, pre_mtimes)

        if not new_receipts:
            current = sorted(_receipt_paths(receipts_dir))
            _fail(f'No receipt created by this invocation in {receipts_dir}; current={current}, pre={sorted(pre_mtimes)}')
            return 1

        _ok(f'Cleanroom Receipt generated by this run: {new_receipts[0].name}')
        return 0
    except subprocess.TimeoutExpired:
        _fail(f'Installed EXE headless clean timed out after {timeout}s')
        return 1
    except Exception as exc:
        _fail(f'Headless proof exception: {exc}')
        return 1
    finally:
        if own_profile is not None:
            _ok(f'Removing installed smoke profile: {own_profile}')
            try:
                shutil.rmtree(str(own_profile), ignore_errors=True)
            except Exception:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--packaged', metavar='EXE', default='',
                        help='Also run packaged EXE smoke test')
    parser.add_argument('--installed-exe', metavar='EXE', default='',
                        help='Run headless proof loop on installed EXE')
    parser.add_argument('--tk-scaling', type=float, default=1.0,
                        help='Simulate display scaling via tk scaling (1.5 = 150%%)')
    parser.add_argument('--headless-only', action='store_true',
                        help='Only run --installed-exe headless proof (skip layout gates)')
    parser.add_argument('--include-150', action='store_true',
                        help='Run additional layout pass at tk scaling 1.5')
    args = parser.parse_args()

    rc = 0
    if not args.headless_only:
        rc = run_scaling_gates(args.tk_scaling if args.tk_scaling != 1.0 else 1.0)
        if args.include_150 and args.tk_scaling == 1.0:
            rc = max(rc, run_scaling_gates(1.5))
    if args.installed_exe:
        rc = max(rc, run_headless_proof(Path(args.installed_exe)))
    elif not args.headless_only:
        if args.packaged:
            rc = max(rc, run_packaged_smoke(Path(args.packaged)))
        elif Path('dist/Cleanroom/Cleanroom.exe').is_file():
            rc = max(rc, run_packaged_smoke(Path('dist/Cleanroom/Cleanroom.exe')))
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
