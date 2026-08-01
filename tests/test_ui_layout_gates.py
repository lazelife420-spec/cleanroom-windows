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
    app._update_home_card_layout()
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
    app._update_home_card_layout()
    app.update_idletasks()


@_home_gates
def test_home_has_six_cards(home_app):
    assert len(home_app._home_tool_cards) == 6


@_home_gates
def test_home_desktop_layout_three_columns(home_app):
    _set_geometry(home_app, 1150, 720)
    grid = home_app._home_tool_grid
    cols = grid.grid_size()[0]
    assert cols == 3, f'expected 3 columns, got {cols}'
    for i, card in enumerate(home_app._home_tool_cards):
        info = card['frame'].grid_info()
        assert int(info.get('row', -1)) == i // 3
        assert int(info.get('column', -1)) == i % 3


@_home_gates
def test_home_grid_columns_have_nonzero_weight(home_app):
    _set_geometry(home_app, 1150, 720)
    grid = home_app._home_tool_grid
    for c in range(3):
        assert grid.grid_columnconfigure(c)['weight'] == 1


@_home_gates
def test_home_grid_rows_have_nonzero_weight(home_app):
    _set_geometry(home_app, 1150, 720)
    grid = home_app._home_tool_grid
    for r in range(2):
        assert grid.grid_rowconfigure(r)['weight'] == 1


@_home_gates
def test_home_no_fixed_empty_spacer_row(home_app):
    _set_geometry(home_app, 1150, 720)
    assert home_app.optimizer_tab.grid_rowconfigure(1)['weight'] == 1
    # No hidden spacer should be weighting the second tab row.
    assert home_app.optimizer_tab.grid_rowconfigure(2)['weight'] == 0


@_home_gates
def test_home_cards_keep_original_commands(home_app):
    for card in home_app._home_tool_cards:
        assert callable(card['command'])
        assert card['btn'].cget('text') == card['action_text']


@_home_gates
def test_home_card_cta_reachable(home_app):
    _set_geometry(home_app, 1150, 720)
    for card in home_app._home_tool_cards:
        btn = card['btn']
        assert btn.winfo_ismapped()
        assert btn.winfo_width() >= 28
        assert btn.winfo_height() >= 18
        assert btn.winfo_x() >= 0
        assert btn.winfo_y() >= 0


@_home_gates
def test_home_narrow_fallback_does_not_hide_cards(home_app):
    _set_geometry(home_app, 920, 580)
    for card in home_app._home_tool_cards:
        assert card['frame'].winfo_ismapped()
        assert card['btn'].winfo_ismapped()


@_home_gates
def test_home_layout_refresh_does_not_duplicate_cards(home_app):
    _set_geometry(home_app, 1150, 720)
    before = [c['frame'] for c in home_app._home_tool_cards]
    home_app._update_home_card_layout()
    home_app.update_idletasks()
    after = [c['frame'] for c in home_app._home_tool_cards]
    assert before == after
    assert len(home_app._home_tool_cards) == 6


@_home_gates
def test_home_navigation_commands_unchanged(home_app):
    _set_geometry(home_app, 1150, 720)
    expected = [3, 6, 5, 2, 4, 1]
    for card, target in zip(home_app._home_tool_cards, expected):
        card['command']()
        home_app.update_idletasks()
        assert home_app.tab_control.index('current') == target


@_home_gates
def test_home_two_column_fallback(home_app):
    # Logical 820 x 580 becomes ~1025 physical at 125% CTk scaling.
    _set_geometry(home_app, 820, 580)
    cols = home_app._home_tool_grid.grid_size()[0]
    assert cols == 2, f'expected 2 columns, got {cols}'


@_home_gates
def test_home_one_column_fallback(home_app):
    # Logical 600 x 580 should become well below 980 physical even after CTk
    # scaling / WM clamping, forcing the 1x6 fallback.
    _set_geometry(home_app, 600, 580)
    cols = home_app._home_tool_grid.grid_size()[0]
    assert cols == 1, f'expected 1 column at narrow width, got {cols}'
    for i, card in enumerate(home_app._home_tool_cards):
        info = card['frame'].grid_info()
        assert int(info.get('row', -1)) == i
        assert int(info.get('column', -1)) == 0


@_home_gates
def test_home_cta_reachable_one_column(home_app):
    _set_geometry(home_app, 600, 580)
    for card in home_app._home_tool_cards:
        btn = card['btn']
        assert btn.winfo_ismapped()
        assert btn.winfo_width() >= 28
        assert btn.winfo_height() >= 18


@_home_gates
def test_home_resize_transition_preserves_cards_and_commands(home_app):
    original = [card['command'] for card in home_app._home_tool_cards]
    # Cycle through the breakpoints and back to desktop.
    for w, h in [(1150, 720), (1050, 680), (820, 580), (740, 580), (1150, 720)]:
        _set_geometry(home_app, w, h)
    assert len(home_app._home_tool_cards) == 6
    for original_cmd, card in zip(original, home_app._home_tool_cards):
        assert card['command'] is original_cmd
        assert card['frame'].winfo_ismapped()
    # No stale grid rows/columns beyond the current layout.
    grid = home_app._home_tool_grid
    cols = grid.grid_size()[0]
    rows = grid.grid_size()[1]
    for c in range(cols, 3):
        assert grid.grid_columnconfigure(c)['weight'] == 0
        assert grid.grid_columnconfigure(c)['minsize'] == 0
    for r in range(rows, 6):
        assert grid.grid_rowconfigure(r)['weight'] == 0
        assert grid.grid_rowconfigure(r)['minsize'] == 0


@_home_gates
def test_home_navigate_away_and_back_no_duplicates(home_app):
    _set_geometry(home_app, 1150, 720)
    before = list(home_app._home_tool_cards)
    home_app._navigate_to_tab(3)
    home_app.update_idletasks()
    home_app._navigate_to_tab(0)
    home_app.update_idletasks()
    after = list(home_app._home_tool_cards)
    assert before == after
    assert len(home_app._home_tool_cards) == 6
    children = home_app._home_tool_grid.winfo_children()
    assert len(children) == 6, f'expected 6 card frames, got {len(children)}'


@_home_gates
def test_home_original_callback_identity_preserved(home_app):
    original_ids = [id(c['command']) for c in home_app._home_tool_cards]
    for _ in range(5):
        home_app._update_home_card_layout()
        home_app.update_idletasks()
    for i, card in enumerate(home_app._home_tool_cards):
        assert id(card['command']) == original_ids[i]


@_home_gates
def test_home_layout_does_not_start_scan_or_destructive_operation(home_app):
    _set_geometry(home_app, 1150, 720)
    assert home_app._cleaner_loading is False
    assert home_app._scan_session_done is False
    # Pressing each card CTA should only change tab, not start scans.
    for card in home_app._home_tool_cards:
        card['command']()
        home_app.update_idletasks()
    assert home_app._cleaner_loading is False
    assert home_app._scan_session_done is False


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
