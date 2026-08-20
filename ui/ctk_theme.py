"""CustomTkinter polish helpers — palette-aware, fully local."""
from __future__ import annotations

import customtkinter as ctk

LOCAL_ONLY_TEXT = (
    'Cleanroom is local-only. No account, no cloud, no telemetry, '
    'no uploaded file lists, and no remote cleanup logic. Receipts, archives, '
    'ledgers, proof packs, and settings stay on this machine.'
)

PROOF_FLOW_TEXT = 'Scan  →  Preview Receipt  →  Archive reviewed items  →  Restore'
LABEL_SCAN = 'Scan'
LABEL_PREVIEW_RECEIPT = 'Preview Receipt'
LABEL_ARCHIVE_CLEAN = 'Archive reviewed items'
LABEL_PROOF_LEDGER = 'Proof Ledger'
LABEL_RESTORE = 'Restore'
LABEL_RESTORE_SELECTED = 'Restore Selected'
LABEL_RESTORE_NOW = 'Restore Now'
LABEL_RESTORE_ALL = 'Restore All Shown'
LABEL_DELETE_ARCHIVE = 'Delete archived copies…'
LABEL_OPEN_ARCHIVE = 'Open Archive Folder'

# Product type scale (Segoe UI)
TYPE_PAGE = 24
TYPE_SECTION = 16
TYPE_BODY = 12
TYPE_TABLE = 11
TYPE_MICRO = 10

# Shared spacing / shell tokens
SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16

RADIUS_SM = 8
RADIUS_MD = 10
RADIUS_LG = 12

ARCHIVE_BANNER_TEXT = (
    'Archive-first mode is ON — Cleanroom moves files to archive before any removal.'
)

TAB_CONTEXT = (
    {
        'title': 'Home',
        'description': 'Proof home — see archive status and choose your next archive-first action.',
        'next': 'Click Scan to review archive candidates, then Preview Receipt before Archive reviewed items.',
    },
    {
        'title': 'Proof Ledger',
        'description': 'Every Cleanroom action, receipt, and custody check in one place.',
        'next': 'Pick an entry to verify custody or roll back a specific action.',
    },
    {
        'title': 'Startup',
        'description': 'Programs that run when Windows starts — folders, registry Run keys, and logon tasks.',
        'next': 'Use the filters below, select a row, then Enable or Disable in the detail panel.',
    },
    {
        'title': 'Cleaner',
        'description': 'Scan configured folders for old installers, temp files, and large items ready for archive review.',
        'next': 'Scan → check candidates → Preview Receipt → Archive reviewed items.',
    },
    {
        'title': 'Uninstaller',
        'description': 'Installed programs with optional leftover scan and force-remove for broken entries.',
        'next': 'Select a program → Uninstall, or scan for leftover folders to archive.',
    },
    {
        'title': 'Restore',
        'description': 'Bring files back from the archive using the cleanup log — nothing is permanently deleted.',
        'next': 'Select archived entries and click Restore Selected.',
    },
    {
        'title': 'Archive',
        'description': 'Browse everything Cleanroom holds in custody — restore, open folders, or permanently delete archived copies.',
        'next': 'Filter by Safe to delete, select rows, then Delete from Archive. Original live files are never touched.',
    },
    {
        'title': 'Settings',
        'description': 'Scan paths, archive folder, age rules, and quick toggles — all stored locally.',
        'next': 'Adjust Quick settings, Save Settings, then re-scan on Cleaner.',
    },
)

STARTUP_FILTER_CONTEXT = {
    'All': (
        'Showing all sources',
        'Startup folders, Registry Run keys, scheduled logon tasks, and disabled backups.',
        'Click a row for the full command path; registry items can be disabled safely.',
    ),
    'Folders': (
        'Startup folder programs',
        'Shortcuts in shell:startup and shell:common startup — per-user and all-users.',
        'Remove unwanted shortcuts from the folder in Explorer, or disable registry entries instead.',
    ),
    'Registry': (
        'Registry Run keys',
        'HKCU/HKLM Run and RunOnce values that launch apps at sign-in.',
        'Select an entry → Disable Selected to back up the value and stop it from running.',
    ),
    'Tasks': (
        'Scheduled logon tasks',
        'Task Scheduler items triggered at user logon or system startup.',
        'Review the command column — disable via Task Scheduler if you do not recognize the task.',
    ),
    'Disabled': (
        'Disabled startup backups',
        'Registry Run values Cleanroom previously disabled — stored so you can re-enable.',
        'Select an entry → Re-enable Selected to restore the original Run key.',
    ),
}


def appearance_for_palette(theme_name: str) -> str:
    return 'light' if theme_name == 'light' else 'dark'


def sync_appearance(theme_name: str) -> None:
    ctk.set_appearance_mode(appearance_for_palette(theme_name))
    ctk.set_default_color_theme('green')


def font(size: int, weight: str = 'normal') -> ctk.CTkFont:
    return ctk.CTkFont(family='Segoe UI', size=size, weight=weight)


def frame(master, fg_color: str, *, corner_radius: int = 0, **kw) -> ctk.CTkFrame:
    return ctk.CTkFrame(master, fg_color=fg_color, corner_radius=corner_radius, **kw)


def label(master, text: str, *, text_color: str, font_size: int = 11,
          weight: str = 'normal', **kw) -> ctk.CTkLabel:
    return ctk.CTkLabel(
        master, text=text, text_color=text_color,
        font=font(font_size, weight), **kw)


def button(master, text: str, command, *, fg_color: str, hover_color: str,
           text_color: str, primary: bool = False, width: int | None = None,
           **kw) -> ctk.CTkButton:
    opts = dict(
        text=text,
        command=command,
        fg_color=fg_color,
        hover_color=hover_color,
        text_color=text_color,
        font=font(11, 'bold' if primary else 'normal'),
        corner_radius=6,
    )
    if width is not None:
        opts['width'] = width
    opts.update(kw)
    takefocus = opts.pop('takefocus', None)
    btn = ctk.CTkButton(master, **opts)
    if takefocus:
        # Pass takefocus down to underlying canvas manually, though CTkButton handles focus internally
        btn._canvas.configure(takefocus=1)
        def _on_focus_in(e):
            btn.configure(border_width=2, border_color=hover_color)
        def _on_focus_out(e):
            bw = opts.get('border_width', 0)
            bc = opts.get('border_color')
            if bc and bc != 'transparent':
                btn.configure(border_width=bw, border_color=bc)
            else:
                btn.configure(border_width=bw, border_color='black')
        def _on_enter(e):
            if command: command()
        btn.bind('<FocusIn>', _on_focus_in)
        btn.bind('<FocusOut>', _on_focus_out)
        btn.bind('<Return>', _on_enter)
        btn.bind('<space>', _on_enter)
    return btn


def switch(master, text: str, variable, command=None, *, text_color: str,
           progress_color: str, button_color: str, button_hover_color: str,
           **kw) -> ctk.CTkSwitch:
    return ctk.CTkSwitch(
        master,
        text=text,
        variable=variable,
        command=command,
        text_color=text_color,
        font=font(11),
        progress_color=progress_color,
        button_color=button_color,
        button_hover_color=button_hover_color,
        **kw,
    )
