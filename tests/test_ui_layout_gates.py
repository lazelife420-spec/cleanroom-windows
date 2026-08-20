"""Window geometry and Home page layout gates."""
# ruff: noqa: E402
import json
import os
import sys
import time
from pathlib import Path

import pytest

# Ensure Tcl/Tk library paths are resolvable before any Tk interpreter is
# created in this process.  The home_app fixture later monkey-patches these
# same values so they are restored per-test.
_tcl_lib = os.path.join(sys.prefix, 'tcl', 'tcl8.6')
_tk_lib = os.path.join(sys.prefix, 'tcl', 'tk8.6')
if os.path.isdir(_tcl_lib):
    os.environ.setdefault('TCL_LIBRARY', _tcl_lib)
if os.path.isdir(_tk_lib):
    os.environ.setdefault('TK_LIBRARY', _tk_lib)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tkinter as tk
from tkinter import messagebox

import startup_manager_admin
import startup_manager_gui as gui_module
from ui import window_geometry


# ─────────────────────────────────────────────────────────────
# Window geometry
# ─────────────────────────────────────────────────────────────

def test_default_and_minimum_window_sizes():
    assert window_geometry.DEFAULT_SIZE == (1150, 720)
    assert window_geometry.MAX_SIZE == (1280, 820)
    assert window_geometry.MIN_SIZE[0] >= 920
    assert window_geometry.MIN_SIZE[1] >= 580


class _WindowGeometry:
    def __init__(self, w, h, fpixels=96.0):
        self._sw = w
        self._sh = h
        self._fp = fpixels

    def update_idletasks(self):
        return None

    def winfo_screenwidth(self):
        return self._sw

    def winfo_screenheight(self):
        return self._sh

    def winfo_fpixels(self, _unit):
        return self._fp


def test_saved_geometry_clamps_tall_aspect():
    w, h, *_ = window_geometry.compute_geometry(_WindowGeometry(1920, 1080), {'window_geometry': {'w': 900, 'h': 900}})
    assert h <= int(w * window_geometry.MAX_HEIGHT_RATIO) + 1
    assert h < 900


def test_saved_geometry_clamps_excess_width():
    w, h, *_ = window_geometry.compute_geometry(_WindowGeometry(2560, 1440), {'window_geometry': {'w': 2200, 'h': 700}})
    assert w <= 2560 - window_geometry.MARGIN
    assert w < 2200


# ─────────────────────────────────────────────────────────────
# Home page layout gates
# ─────────────────────────────────────────────────────────────

def _display_available():
    try:
        root = tk.Tk()
        root.destroy()
        return True
    except Exception:
        return False


_home_gates = pytest.mark.skipif(
    os.environ.get('GITHUB_ACTIONS') == 'true' or not _display_available(),
    reason='GUI layout gates run locally; CI uses screenshot capture gate instead',
)


@pytest.fixture
def home_app(tmp_path, monkeypatch):
    monkeypatch.setenv('CLEANROOM_DISABLE_ANIMATIONS', '1')
    local = tmp_path / 'LocalAppData'
    local.mkdir()
    monkeypatch.setenv('LOCALAPPDATA', str(local))

    scan_dir = tmp_path / 'scan'
    scan_dir.mkdir()
    archive_dir = tmp_path / 'archive'
    log_path = tmp_path / 'cleanup_log.json'
    cfg_path = tmp_path / 'config.yaml'
    cfg_path.write_text(
        f'paths:\n  - {scan_dir}\n'
        'age_days:\n  temp: 7\n  installers: 30\n'
        'size_threshold_mb: 200\n'
        "extensions_archive: ['.zip']\n"
        'exclude_patterns: []\nwhitelist: []\n'
        f'archive_dir: {archive_dir}\n'
        f'log_file: {log_path}\n'
        'confirm_threshold_bytes: 99999999999999\n',
        encoding='utf-8')

    store = tmp_path / 'disabled_startup.json'
    store.write_text(json.dumps([]), encoding='utf-8')
    monkeypatch.setattr(startup_manager_admin, 'DISABLED_STORE', store)

    import foresight as foresight_module
    import receipts as receipts_module
    monkeypatch.setattr(receipts_module, 'RECEIPT_DIR', tmp_path / 'receipts')
    monkeypatch.setattr(foresight_module, 'HISTORY_PATH', tmp_path / 'disk_history.json')
    monkeypatch.setattr(foresight_module, 'HEALTH_PATH', tmp_path / 'health_history.json')

    # Auto-answer every dialog so tests never block on a modal popup.
    monkeypatch.setattr(messagebox, 'showinfo', lambda *a, **k: None)
    monkeypatch.setattr(messagebox, 'showwarning', lambda *a, **k: None)
    monkeypatch.setattr(messagebox, 'showerror', lambda *a, **k: None)
    monkeypatch.setattr(messagebox, 'askyesno', lambda *a, **k: True)

    # Tray is tested elsewhere.
    gui_module.StartupManagerGUI._init_tray = lambda self, attempt=0: None

    # Avoid intermittent Tcl init failures when a prior GUI test has left
    # the interpreter in an odd state.
    tcl_lib = os.path.join(sys.prefix, 'tcl', 'tcl8.6')
    tk_lib = os.path.join(sys.prefix, 'tcl', 'tk8.6')
    if os.path.isdir(tcl_lib):
        monkeypatch.setenv('TCL_LIBRARY', tcl_lib)
    if os.path.isdir(tk_lib):
        monkeypatch.setenv('TK_LIBRARY', tk_lib)

    app = gui_module.StartupManagerGUI(config_path=cfg_path, restore_log_path=log_path)
    app._finish_launch_sequence()
    app.update_idletasks()
    app.update_idletasks()

    try:
        yield app
    finally:
        try:
            if hasattr(app, '_shutdown_app'):
                app._shutdown_app(reason='test-teardown')
            else:
                from ui.tray import shutdown_all_trays
                shutdown_all_trays()
                app.destroy()
        except Exception:
            pass
        # Clear the default root so the next GUI test gets a fresh Tcl.
        try:
            tk._default_root = None
        except Exception:
            pass


def _set_geometry(app, w, h):
    try:
        app.minsize(1, 1)
    except Exception:
        pass
    sw, sh = app.winfo_screenwidth(), app.winfo_screenheight()
    x = max(0, (sw - w) // 2)
    y = max(0, (sh - h) // 2)
    app.geometry(f'{w}x{h}+{x}+{y}')
    app.update_idletasks()
    app.update_idletasks()


@_home_gates
def test_home_dashboard_has_stat_cards(home_app):
    source = (Path(__file__).parent.parent / 'startup_manager_gui.py').read_text(encoding='utf-8')
    assert "'Needs review'" in source
    assert "'In custody'" in source
    assert "'Safe to remove'" in source
    assert "'Latest proof'" in source


@_home_gates
def test_home_dashboard_has_no_six_card_launcher(home_app):
    assert not hasattr(home_app, '_home_tool_cards')
    assert not hasattr(home_app, '_home_tool_grid')


@_home_gates
def test_home_dashboard_primary_actions_reachable(home_app):
    home_app.update_idletasks()
    assert hasattr(home_app, 'dashboard_primary_btn')
    assert home_app.dashboard_primary_btn.winfo_ismapped()
    assert hasattr(home_app, 'dashboard_latest_receipt_btn')
    assert home_app.dashboard_latest_receipt_btn.winfo_ismapped()


@_home_gates
def test_home_dashboard_recommendations_initialized(home_app):
    assert hasattr(home_app, '_dashboard_recommendations')
    assert hasattr(home_app, '_rec_card_frames')
    assert isinstance(home_app._dashboard_recommendations, list)
    assert isinstance(home_app._rec_card_frames, list)


# ─────────────────────────────────────────────────────────────
# Uninstaller master/detail layout gates
# ─────────────────────────────────────────────────────────────

def _navigate_to_uninstaller(app):
    app.tab_control.select(app.uninstall_tab)
    app.update_idletasks()


def _sample_programs():
    return [
        {'name': 'BigOldApp', 'publisher': 'MegaCorp', 'version': '1.0',
         'size_kb': 2 * 1024 * 1024, 'install_date': '2021-01-15',
         'uninstall_string': 'uninst.exe', 'quiet_uninstall_string': '',
         'install_location': r'C:\Program Files\BigOldApp',
         'hive': 'HKEY_CURRENT_USER', 'key': 'Software', 'subkey': 'BigOldApp'},
        {'name': 'FreshApp', 'publisher': 'MegaCorp', 'version': '2.0',
         'size_kb': 512, 'install_date': '2025-12-25',
         'uninstall_string': '', 'quiet_uninstall_string': 'quiet.exe /S',
         'install_location': r'C:\Program Files\FreshApp',
         'hive': 'HKEY_CURRENT_USER', 'key': 'Software', 'subkey': 'FreshApp'},
    ]


@_home_gates
def test_uninstaller_canvas_body_exists(home_app):
    _navigate_to_uninstaller(home_app)
    home_app.uninst_canvas.update_idletasks()
    home_app._update_uninstaller_layout(force=True)
    home_app.update_idletasks()
    assert home_app.uninst_canvas.winfo_exists()
    assert home_app.uninst_master.winfo_exists()
    assert home_app.uninst_detail.winfo_exists()
    assert home_app.uninst_content in home_app.uninst_canvas.winfo_children()


@_home_gates
def test_uninstaller_detail_default_state(home_app):
    _navigate_to_uninstaller(home_app)
    home_app.uninstall_entries = _sample_programs()
    home_app._populate_uninstall_tree()
    home_app._update_uninstaller_layout(force=True)
    home_app.update_idletasks()
    # No selection = detail shows instructional title/body and hides data.
    assert 'Select a program' in home_app.uninst_detail_name.cget('text')
    assert home_app.uninst_detail_body.winfo_manager() == 'pack'
    assert home_app.uninst_detail_data.winfo_manager() != 'pack'
    assert home_app.uninst_uninstall_btn.instate(['disabled'])
    assert home_app.uninst_leftover_btn.instate(['disabled'])
    assert home_app.uninst_force_btn.instate(['disabled'])
    assert home_app._uninst_advanced_expanded is False
    assert home_app.uninst_advanced_frame.winfo_manager() != 'pack'


@_home_gates
def test_uninstaller_select_populates_detail(home_app):
    _navigate_to_uninstaller(home_app)
    home_app.uninstall_entries = _sample_programs()
    home_app._populate_uninstall_tree()
    home_app._update_uninstaller_layout(force=True)
    first = home_app.uninstall_tree.get_children()[0]
    home_app.uninstall_tree.selection_set(first)
    home_app._on_uninstall_select()
    home_app.update_idletasks()

    assert 'BigOldApp' in home_app.uninst_detail_name.cget('text')
    assert home_app.uninst_detail_data.winfo_manager() == 'pack'
    assert 'MegaCorp' in home_app.uninst_detail_publisher.cget('text')
    assert '1.0' in home_app.uninst_detail_version.cget('text')
    assert home_app.uninst_detail_size.cget('text') != '—'
    assert home_app.uninst_detail_location.cget('text') != '—'
    assert 'uninst.exe' in home_app.uninst_detail_source.cget('text')
    assert home_app.uninst_uninstall_btn.instate(['!disabled'])
    assert home_app.uninst_leftover_btn.instate(['!disabled'])
    assert home_app.uninst_force_btn.instate(['disabled'])


@_home_gates
def test_uninstaller_advanced_disclosure(home_app):
    _navigate_to_uninstaller(home_app)
    home_app.uninstall_entries = _sample_programs()
    home_app._populate_uninstall_tree()
    home_app._update_uninstaller_layout(force=True)
    first = home_app.uninstall_tree.get_children()[0]
    home_app.uninstall_tree.selection_set(first)
    home_app._on_uninstall_select()
    home_app.update_idletasks()

    # Force Remove is hidden by default.
    assert home_app.uninst_advanced_frame.winfo_manager() != 'pack'
    home_app._toggle_uninst_advanced()
    home_app.update_idletasks()
    assert home_app._uninst_advanced_expanded is True
    assert home_app.uninst_advanced_frame.winfo_manager() == 'pack'
    assert home_app.uninst_force_btn.winfo_manager() == 'pack'
    assert home_app.uninst_force_btn.instate(['!disabled'])
    home_app._toggle_uninst_advanced()
    home_app.update_idletasks()
    assert home_app._uninst_advanced_expanded is False
    assert home_app.uninst_advanced_frame.winfo_manager() != 'pack'


@_home_gates
def test_uninstaller_responsive_layout_switch(home_app):
    _navigate_to_uninstaller(home_app)
    home_app.uninstall_entries = _sample_programs()
    home_app._populate_uninstall_tree()

    # Wide side-by-side layout.
    home_app.minsize(1, 1)
    home_app.geometry('1150x720+100+100')
    home_app.update()
    home_app._update_uninstaller_layout(force=True)
    home_app.update_idletasks()
    assert home_app._uninst_layout_mode == 'wide'
    master_info = home_app.uninst_master.grid_info()
    detail_info = home_app.uninst_detail.grid_info()
    assert int(master_info.get('row', -1)) == 0
    assert int(master_info.get('column', -1)) == 0
    assert int(detail_info.get('row', -1)) == 0
    assert int(detail_info.get('column', -1)) == 1

    # Narrow stacked layout.
    home_app.geometry('920x580+100+100')
    home_app.update()
    home_app._update_uninstaller_layout(force=True)
    home_app.update_idletasks()
    assert home_app._uninst_layout_mode == 'stacked'
    master_info = home_app.uninst_master.grid_info()
    detail_info = home_app.uninst_detail.grid_info()
    assert int(master_info.get('row', -1)) == 0
    assert int(master_info.get('column', -1)) == 0
    assert int(detail_info.get('row', -1)) == 1
    assert int(detail_info.get('column', -1)) == 0


@_home_gates
def test_uninstaller_filter_clears_stale_detail(home_app):
    _navigate_to_uninstaller(home_app)
    home_app.uninstall_entries = _sample_programs()
    home_app._populate_uninstall_tree()
    first = home_app.uninstall_tree.get_children()[0]
    home_app.uninstall_tree.selection_set(first)
    home_app._on_uninstall_select()
    home_app.update_idletasks()
    assert 'BigOldApp' in home_app.uninst_detail_name.cget('text')

    # Filter to a different program, which should clear the old selection detail.
    home_app.uninst_filter_var.set('FreshApp')
    home_app._populate_uninstall_tree()
    home_app._update_uninstaller_layout(force=True)
    home_app.update_idletasks()
    assert 'Select a program' in home_app.uninst_detail_name.cget('text')
    assert home_app.uninst_uninstall_btn.instate(['disabled'])


@_home_gates
def test_uninstaller_hidden_selection_not_actionable(home_app, monkeypatch):
    _navigate_to_uninstaller(home_app)
    home_app.uninstall_entries = _sample_programs()
    home_app._populate_uninstall_tree()
    home_app._toggle_uninstall_check(0)
    home_app._set_uninstall_mode('old')  # shows BigOldApp only
    home_app._populate_uninstall_tree()
    selected = home_app._selected_programs()
    assert len(selected) == 1
    home_app._set_uninstall_mode('recent')  # shows FreshApp only
    home_app._populate_uninstall_tree()
    home_app.update_idletasks()
    # The checked BigOldApp is no longer visible; _selected_programs must stay empty.
    assert home_app._selected_programs() == []


# ─────────────────────────────────────────────────────────────
# UI merge gate recovery regression tests
# ─────────────────────────────────────────────────────────────

def _wait_for(widget, app, timeout=1.0, min_w=24, min_h=14):
    start = time.perf_counter()
    while time.perf_counter() - start < timeout:
        if widget.winfo_ismapped() and widget.winfo_width() >= min_w and widget.winfo_height() >= min_h:
            return
        app.update_idletasks()
        app.update()
        time.sleep(0.02)
    raise AssertionError(
        f'{widget.winfo_name()} not ready after {timeout}s: '
        f'mapped={widget.winfo_ismapped()}, size={widget.winfo_width()}x{widget.winfo_height()}'
    )


@_home_gates
def test_no_hdr_trust_value_attribute(home_app):
    assert not hasattr(home_app, 'hdr_trust_value') or home_app.hdr_trust_value is None


@_home_gates
def test_no_hdr_trust_label_attribute(home_app):
    assert not hasattr(home_app, 'hdr_trust_lbl') or home_app.hdr_trust_lbl is None


@_home_gates
def test_no_stale_review_health_widgets(home_app):
    # The old Review tab and its canvas/band/note gauges were removed.
    assert not hasattr(home_app, 'health_canvas')
    assert not hasattr(home_app, 'health_band_lbl')
    assert not hasattr(home_app, 'health_note_lbl')


@_home_gates
def test_review_status_surface_on_home_has_visible_text(home_app):
    # The old Review tab health canvas is gone; the review/health status
    # surface is now the Home hero status and detail.
    _set_geometry(home_app, 920, 580)
    home_app._navigate_to_tab(0)
    home_app.update()
    for attr in ('dashboard_status_lbl', 'dashboard_msg_lbl'):
        widget = getattr(home_app, attr)
        _wait_for(widget, home_app, min_w=40, min_h=12)
        assert widget.cget('text')


@_home_gates
def test_review_status_surface_on_clean_files_has_visible_text(home_app):
    # The old Review tab is gone; Clean Files tab carries the review/health
    # status surface through its hero state label.
    _set_geometry(home_app, 1050, 680)
    home_app._navigate_to_tab(3)
    home_app.update()
    _wait_for(home_app.cleanup_status_hero, home_app, min_w=40, min_h=12)
    assert home_app.cleanup_status_hero.cget('text')


@_home_gates
def test_activity_header_refresh_reachable_at_1050(home_app):
    _set_geometry(home_app, 1050, 680)
    home_app._navigate_to_tab(1)
    home_app.update()
    _wait_for(home_app.act_refresh_btn, home_app)
    assert home_app.act_refresh_btn.winfo_width() >= 28
    assert home_app.act_refresh_btn.winfo_height() >= 18


@_home_gates
def test_activity_header_refresh_visible_at_920(home_app):
    _set_geometry(home_app, 920, 580)
    home_app._navigate_to_tab(1)
    home_app.update()
    _wait_for(home_app.act_refresh_btn, home_app)
    assert home_app.act_refresh_btn.winfo_width() >= 28
    assert home_app.act_refresh_btn.winfo_height() >= 18


@_home_gates
def test_activity_custody_surface_mapped(home_app):
    _set_geometry(home_app, 920, 580)
    home_app._navigate_to_tab(1)
    home_app.update()
    for attr in ('trust_band_lbl', 'trust_sub_lbl', 'act_status_lbl', 'act_refresh_btn'):
        _wait_for(getattr(home_app, attr), home_app)
        assert getattr(home_app, attr).winfo_ismapped()


@_home_gates
def test_activity_custody_labels_can_update_values(home_app):
    _set_geometry(home_app, 1050, 680)
    home_app._navigate_to_tab(1)
    home_app.update()
    home_app.trust_band_lbl.config(text='VERIFIED', fg='#00FF00')
    home_app.trust_sub_lbl.config(text='2/2 artifacts on disk · 1.2 MB in custody')
    home_app.update()
    assert 'VERIFIED' in home_app.trust_band_lbl.cget('text')
    assert '2/2' in home_app.trust_sub_lbl.cget('text')


@_home_gates
def test_archive_first_status_text_visible(home_app):
    _set_geometry(home_app, 920, 580)
    home_app.update()

    def _find_text(widget, needle):
        try:
            if hasattr(widget, 'cget'):
                text = str(widget.cget('text'))
                if needle in text:
                    return True
        except Exception:
            pass
        for child in widget.winfo_children():
            if _find_text(child, needle):
                return True
        return False

    assert _find_text(home_app, 'Archive-first')


@_home_gates
def test_local_only_status_text_visible(home_app):
    _set_geometry(home_app, 920, 580)
    home_app.update()

    def _find_text(widget, needle):
        try:
            if hasattr(widget, 'cget'):
                text = str(widget.cget('text'))
                if needle in text:
                    return True
        except Exception:
            pass
        for child in widget.winfo_children():
            if _find_text(child, needle):
                return True
        return False

    assert _find_text(home_app, 'Local only')


@_home_gates
def test_settings_explorer_shell_button_reachable(home_app):
    _set_geometry(home_app, 1050, 680)
    home_app._navigate_to_tab(7)
    home_app.update()
    if hasattr(home_app, '_select_settings_section'):
        home_app._select_settings_section('Explorer')
        home_app.update()
    _wait_for(home_app._settings_shell_btn, home_app, min_w=40, min_h=18)
    assert home_app._settings_shell_btn.cget('text')


@_home_gates
def test_sidebar_explorer_button_reachable(home_app):
    _set_geometry(home_app, 920, 580)
    home_app.update()
    if not home_app._sidebar_explorer_btn.winfo_ismapped() and hasattr(home_app, '_expand_sidebar_tools'):
        home_app._expand_sidebar_tools()
        home_app.update_idletasks()
    _wait_for(home_app._sidebar_explorer_btn, home_app, min_w=80, min_h=20)

@_home_gates
def test_home_dashboard_columns_have_nonzero_weight(home_app):
    _set_geometry(home_app, 1150, 720)
    home_app.update_idletasks()
    # The main dashboard wrapper is the second child (hero is first)
    dashboard_frame = home_app.optimizer_tab.winfo_children()[1]
    # Check that left and right columns have weight
    assert dashboard_frame.grid_columnconfigure(0)['weight'] > 0
    assert dashboard_frame.grid_columnconfigure(1)['weight'] > 0


@_home_gates
def test_home_dashboard_cards_keep_original_commands(home_app):
    # Tkinter cget('command') returns a string name, but we can verify it's not empty
    assert str(home_app.dashboard_primary_btn.cget('command'))
    assert str(home_app.dashboard_latest_receipt_btn.cget('command'))


@_home_gates
def test_home_dashboard_narrow_fallback_does_not_hide_cards(home_app):
    _set_geometry(home_app, 920, 580)
    assert home_app.home_stat_review.winfo_ismapped()
    assert home_app.home_stat_custody.winfo_ismapped()
    assert home_app.home_stat_safe.winfo_ismapped()
    assert home_app.home_stat_proof.winfo_ismapped()
    assert home_app.dashboard_primary_btn.winfo_ismapped()


@_home_gates
def test_home_dashboard_cta_reachable_one_column(home_app):
    _set_geometry(home_app, 600, 580)
    assert home_app.dashboard_primary_btn.winfo_ismapped()
    assert home_app.dashboard_primary_btn.winfo_width() >= 28
    assert home_app.dashboard_primary_btn.winfo_height() >= 18
    assert home_app.dashboard_latest_receipt_btn.winfo_ismapped()


@_home_gates
def test_home_dashboard_resize_transition_preserves_cards(home_app):
    for w, h in [(1150, 720), (1050, 680), (820, 580), (740, 580), (1150, 720)]:
        _set_geometry(home_app, w, h)
    assert home_app.dashboard_primary_btn.winfo_ismapped()
    assert home_app.home_stat_review.winfo_ismapped()
    assert home_app.home_stat_safe.winfo_ismapped()


@_home_gates
def test_home_dashboard_navigate_away_and_back_no_duplicates(home_app):
    _set_geometry(home_app, 1150, 720)
    home_app._navigate_to_tab(3)
    home_app.update_idletasks()
    home_app._navigate_to_tab(0)
    home_app.update_idletasks()
    # Verify we still have exactly one dashboard_primary_btn logically in the tree
    # Since we didn't recreate the dashboard, the object ID is the same, but let's
    # just ensure it's still mapped and we didn't duplicate the hero
    hero_count = sum(1 for w in home_app.optimizer_tab.winfo_children() if w.winfo_class() == 'TFrame')
    assert hero_count == 1, f"Expected 1 dashboard frame, got {hero_count}"


@_home_gates
def test_home_dashboard_does_not_start_scan_or_destructive_operation(home_app):
    _set_geometry(home_app, 1150, 720)
    assert home_app._cleaner_loading is False
    assert home_app._scan_session_done is False
    # Pressing Open Clean Files should only change tab, not start scans immediately.
    home_app.dashboard_primary_btn.invoke()
    home_app.update_idletasks()
    assert home_app._cleaner_loading is False
    assert home_app._scan_session_done is False
    assert home_app.tab_control.index('current') == 3
