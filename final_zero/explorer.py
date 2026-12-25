"""Qt editor for Final Zero's own per-user Explorer registrations."""
from PySide6.QtWidgets import QDialog, QInputDialog, QVBoxLayout

import shell_context_menu as shell
from final_zero.models import Column
from final_zero.widgets import DataPage, button


class ExplorerMenusDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.owner = window
        self.config = shell.default_config()
        self.setWindowTitle('Final Zero Explorer commands')
        self.resize(1060, 630)
        layout = QVBoxLayout(self)
        self.page = DataPage('Explorer commands',
            'Manage only Final Zero’s per-user right-click commands. Changes are applied when you click Install.',
            (Column('name', 'Menu label'), Column('scope', 'Where it appears'), Column('action', 'Final Zero action')),
            checkable=True)
        layout.addWidget(self.page)
        self.page.tools.addWidget(button('Add custom command…', self.add_custom))
        self.page.tools.addWidget(button('Remove selected custom', self.remove_custom))
        self.remove_btn = button('Remove installed commands…', self.remove, kind='danger')
        self.install_btn = button('Install checked commands…', self.install, kind='primary')
        self.page.footer.addWidget(self.remove_btn)
        self.page.footer.addWidget(self.install_btn)
        self.page.footer.addWidget(button('Close', self.close))
        self.packaged = False
        self.loaded = False
        self.update_actions()
        window.runner.start('explorer-load', lambda cancel, progress: window.service.explorer_state())

    def apply_result(self, kind, result):
        self.config = result['config']
        if kind == 'explorer-load':
            self.packaged = result['packaged']
            self.loaded = True
        self.render()
        self.page.summary.setText(result.get('message') or (
            'Source mode: install commands from the packaged app.' if not self.packaged else 'Check commands, then install them for your Windows user.'))
        self.update_actions()

    def update_actions(self):
        live = self.owner.service.sandbox_root is None
        busy = bool(self.owner.runner.task)
        self.install_btn.setEnabled(self.loaded and live and self.packaged and not busy)
        self.remove_btn.setEnabled(self.loaded and live and not busy)

    def render(self):
        rows = []
        for preset in shell.PRESETS:
            rows.append({'name': preset['label'], 'id': preset['id'], 'scope': shell.TARGETS[preset['target']][0],
                         'action': preset['action'], 'enabled': self.config['presets'].get(preset['id'], False), 'preset': True})
        for item in self.config.get('custom', []):
            rows.append({'name': item['label'], 'id': item['id'], 'scope': shell.TARGETS[item['target']][0],
                         'action': item.get('action') or 'custom arguments', 'enabled': item.get('enabled', True), 'preset': False})
        self.page.model.replace(rows)
        self.page.model.check_rows(i for i, row in enumerate(self.page.model.rows) if row['enabled'])

    def edited_config(self):
        enabled = {row['id'] for row in self.page.model.checked_records()}
        return {'presets': {p['id']: p['id'] in enabled for p in shell.PRESETS},
                'custom': [dict(c, enabled=c['id'] in enabled) for c in self.config.get('custom', [])]}

    def add_custom(self):
        from uuid import uuid4
        name, ok = QInputDialog.getText(self, 'Custom Explorer command', 'Menu label:')
        if not ok or not name.strip():
            return
        targets = list(shell.TARGETS)
        target, ok = QInputDialog.getItem(self, 'Where should it appear?', 'Target:', targets, 0, False)
        if not ok:
            return
        action, ok = QInputDialog.getItem(self, 'Final Zero action', 'Action:', list(shell.ACTION_TEMPLATES), 0, False)
        if not ok:
            return
        self.config = self.edited_config()
        self.config['custom'].append({'id': 'custom_' + uuid4().hex[:10], 'label': name.strip(),
            'target': target, 'action': action, 'custom_args': '', 'enabled': True})
        self.render()

    def remove_custom(self):
        selected = {r['id'] for r in self.page.selected() if not r['preset']}
        self.config = self.edited_config()
        self.config['custom'] = [c for c in self.config['custom'] if c['id'] not in selected]
        self.render()

    def install(self):
        if self.owner.confirm('Install Final Zero Explorer commands?',
            'Apply the checked right-click commands for your Windows user? Only Final Zero-owned keys are changed.'):
            cfg = self.edited_config()
            self.owner.runner.start('explorer-install', lambda cancel, progress: self.owner.service.explorer_install(cfg))

    def remove(self):
        if self.owner.confirm('Remove Final Zero Explorer commands?', 'Remove Final Zero-owned right-click commands for your Windows user?'):
            self.owner.runner.start('explorer-remove', lambda cancel, progress: self.owner.service.explorer_remove())
