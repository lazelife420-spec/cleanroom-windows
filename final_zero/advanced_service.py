"""Registry, force removal, schedules and supporting native tools."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import stat
import sys
from pathlib import Path
from uuid import uuid4

import brand
import receipts
import registry_operations
import task_scheduler
import uninstaller


def issue_id(issue):
    return hashlib.sha256(json.dumps(issue, sort_keys=True).encode('utf-8')).hexdigest()


def safe_force_directory(path):
    original = Path(path)
    if any(p.is_symlink() or getattr(p, 'is_junction', lambda: False)() for p in (original, *original.parents)):
        return False
    p = Path(path).resolve()
    home = Path.home().resolve()
    protected = [home, Path(p.anchor), Path(sys.executable).parent,
                 Path(__file__).resolve().parents[1], brand.user_data_dir()]
    protected += [Path(v).resolve() for k in ('WINDIR', 'ProgramFiles', 'ProgramFiles(x86)',
                   'LOCALAPPDATA', 'APPDATA', 'PROGRAMDATA') if (v := os.environ.get(k))]
    if any(p == root or root.is_relative_to(p) for root in protected):
        return False
    subtrees = [home / n for n in ('.proof-foundry', '.factory', '.codex', '.agents', '.wrangler', '.claude')]
    subtrees += [brand.user_data_dir(), Path(os.environ.get('WINDIR', r'C:\Windows')),
                 Path(sys.executable).parent, Path(__file__).resolve().parents[1]]
    return not any(p == root or p.is_relative_to(root) for root in subtrees)


def _force_directory_snapshot(path):
    """Fingerprint the reviewed folder and contents without following links."""
    path = Path(path)
    digest = hashlib.sha256()
    total = 0

    def metadata(node):
        info = node.stat(follow_symlinks=False)
        return (info.st_dev, info.st_ino, info.st_mode, info.st_size,
                info.st_mtime_ns, info.st_ctime_ns,
                getattr(info, 'st_file_attributes', 0), getattr(info, 'st_reparse_tag', 0))

    root_stat = metadata(path)
    if not stat.S_ISDIR(root_stat[2]) or path.is_symlink() or getattr(path, 'is_junction', lambda: False)():
        raise ValueError('A force-remove folder is no longer a regular directory. Open a fresh preview.')
    pending = [path]
    while pending:
        node = pending.pop()
        values = metadata(node)
        linked = node.is_symlink() or getattr(node, 'is_junction', lambda: False)()
        digest.update(json.dumps([node.relative_to(path).as_posix(), values, linked]).encode('utf-8'))
        if stat.S_ISREG(values[2]):
            total += values[3]
        elif stat.S_ISDIR(values[2]) and not linked:
            with os.scandir(node) as stream:
                pending.extend(sorted((Path(item.path) for item in stream), key=lambda item: item.name.casefold(), reverse=True))
    if metadata(path) != root_stat:
        raise ValueError('A force-remove folder changed during review. Open a fresh preview.')
    return digest.hexdigest(), total


class AdvancedService:
    @staticmethod
    def _receipt_after_action(entries):
        """Receipt output must not hide already journaled mutation results."""
        if not entries:
            return None, ''
        try:
            return receipts.write_receipt(entries), ''
        except Exception as error:
            return None, f'Changes are recorded in Activity, but the receipt could not be saved: {error}'

    def init_advanced(self, registry_gateway=None, scheduler=None):
        self.registry_gateway = registry_gateway or registry_operations.WindowsRegistry()
        self.scheduler = scheduler or task_scheduler.WindowsTaskScheduler()
        self._registry_choices = {}
        self._force_plans = {}

    def system_changes_allowed(self):
        if self.sandbox_root is not None:
            raise ValueError('Windows system changes are disabled in demo mode. Open Final Zero normally to use this tool.')

    def scan_registry(self, options, cancel=None):
        self.system_changes_allowed()
        issues = self.registry_gateway.scan(options, cancel)
        rows = [dict(i, identity=issue_id(i), name=i['display'], path=registry_operations.target_path(i)) for i in issues]
        self._registry_choices = {r['identity']: r for r in rows}
        self._registry_options = dict(options)
        return {'rows': rows}

    def repair_registry(self, identities):
        self.system_changes_allowed()
        selected = [self._registry_choices[i] for i in identities if i in self._registry_choices]
        if len(selected) != len(set(identities)) or not selected:
            raise ValueError('Select current registry scan results first.')
        fresh = self.scan_registry(self._registry_options)['rows']
        valid = {r['identity'] for r in fresh}
        stale = [r for r in selected if r['identity'] not in valid]
        result = registry_operations.archive_targets([r for r in selected if r['identity'] in valid],
            self.archive_dir / 'registry_health', self.log_path, gateway=self.registry_gateway)
        result['failed'].extend({'target': r, 'error': 'This finding changed since the preview. It was not modified.', 'backup': None} for r in stale)
        result['receipt'], result['warning'] = self._receipt_after_action(result['entries'])
        result['snapshot'] = self.snapshot()
        result['rows'] = self.scan_registry(self._registry_options)['rows']
        return result

    def force_preview(self, program):
        self.system_changes_allowed()
        identity = tuple(program.get(k, '') for k in ('hive', 'key', 'subkey'))
        current = next((p for p in self.programs() if tuple(p.get(k, '') for k in ('hive', 'key', 'subkey')) == identity), None)
        if current is None or not all(identity):
            raise ValueError('The Programs registration changed. Refresh the installed-program list.')
        folders, keys = self.force_targets(current)
        rows = []
        for folder in folders:
            if safe_force_directory(folder):
                try:
                    signature, size = _force_directory_snapshot(folder)
                except OSError:
                    continue
                rows.append({'name': Path(folder).name, 'path': folder, 'kind': 'Folder', 'size': size,
                             '_force_fingerprint': signature})
        for key in keys:
            rows.append({'name': key.rsplit('\\', 1)[-1], 'path': key, 'kind': 'Registry key', 'size': None})
        token = uuid4().hex
        plan = {'token': token, 'program': dict(current), 'rows': rows,
                'registration': uninstaller.uninstall_key_path(current)}
        self._force_plans[token] = plan
        return plan

    def force_targets(self, program):
        return uninstaller.collect_force_remove_targets(program)

    def force_apply(self, token, selected_paths, remove_registration, *, folder_action='archive'):
        self.system_changes_allowed()
        plan = self._force_plans.pop(token, None)
        if plan is None:
            raise ValueError('Open a fresh force-remove preview before continuing.')
        if not selected_paths and not remove_registration:
            raise ValueError('Select at least one force-remove target.')
        allowed = {r['path']: r for r in plan['rows']}
        if not set(selected_paths).issubset(allowed):
            raise ValueError('The selection contains targets outside the reviewed plan.')
        current = self.programs()
        identity = tuple(plan['program'][k] for k in ('hive', 'key', 'subkey'))
        same = next((p for p in current if tuple(p.get(k, '') for k in ('hive', 'key', 'subkey')) == identity), None)
        if same is None or any(same.get(k) != plan['program'].get(k) for k in
                               ('name', 'publisher', 'install_location', 'uninstall_string', 'quiet_uninstall_string')):
            raise ValueError('The program registration is no longer current. Nothing was changed.')
        folders = [p for p in selected_paths if allowed[p]['kind'] == 'Folder']
        if any(not safe_force_directory(p) for p in folders):
            raise ValueError('A folder is now protected. Nothing was changed.')
        if folder_action not in ('archive', 'delete'):
            raise ValueError('Choose archive or permanent deletion for folders.')
        # Recheck every reviewed directory before any folder or registry mutation.
        # A path alone is insufficient: an unrelated directory can replace it.
        for folder in folders:
            try:
                signature, _ = _force_directory_snapshot(folder)
            except (OSError, ValueError) as error:
                raise ValueError('A force-remove folder changed after review. Nothing was changed. Open a fresh preview.') from error
            if signature != allowed[folder].get('_force_fingerprint'):
                raise ValueError('A force-remove folder changed after review. Nothing was changed. Open a fresh preview.')
        if folder_action == 'delete':
            from directory_cleanup import delete_directories
            moved, failed = delete_directories(folders, self.log_path, allowed=safe_force_directory)
        else:
            moved = uninstaller.archive_leftovers(folders, self.archive_dir, self.log_path) if folders else []
            failed = [{'target': {'display': p}, 'error': 'Folder could not be archived.'} for p in folders if p not in {r['src'] for r in moved}]
        targets = []
        for path in selected_paths:
            if allowed[path]['kind'] == 'Registry key':
                hive, key = path.split('\\', 1)
                targets.append({'hive': hive, 'key': key, 'display': path, 'reason': 'registry-leftover'})
        if remove_registration:
            p = plan['program']
            targets.append({'hive': p['hive'], 'key': p['key'] + '\\' + p['subkey'],
                            'display': p['name'], 'reason': 'program-registration'})
        result = registry_operations.archive_targets(targets, self.archive_dir / 'uninstall_leftovers' / 'registry',
            self.log_path, gateway=self.registry_gateway) if targets else {'entries': [], 'removed': [], 'failed': []}
        result['failed'] += failed
        result['folders'] = moved
        result['folder_action'] = folder_action
        result['receipt'], result['warning'] = self._receipt_after_action(moved + result['entries'])
        result['snapshot'] = self.snapshot()
        result['programs'] = self.programs()
        return result

    def schedule_status(self):
        if self.sandbox_root is not None:
            return {'exists': False, 'owned': True, 'enabled': False, 'demo': True}
        return self.scheduler.status()

    def schedule_save(self, settings):
        self.system_changes_allowed()
        return self.scheduler.save(self.config_path, settings)

    def schedule_remove(self):
        self.system_changes_allowed()
        return self.scheduler.remove()

    def schedule_run(self):
        self.system_changes_allowed()
        return self.scheduler.run_now()

    def rewind_days(self):
        days = {}
        for row in self.snapshot()['records']:
            if row['restorable']:
                date = str(row.get('when') or '')[:10] or 'Unknown'
                day = days.setdefault(date, {'name': date, 'date': date, 'count': 0, 'size': 0})
                day['count'] += 1
                day['size'] += int(row.get('size') or 0)
        return sorted(days.values(), key=lambda r: r['date'], reverse=True)

    def rewind(self, date):
        rows = [r for r in self.snapshot()['records'] if r['restorable'] and str(r.get('when') or '')[:10] == date]
        if not rows:
            raise ValueError('There are no restorable items left for that day.')
        return self.restore(rows)

    def diagnostics(self):
        from PySide6.QtCore import qVersion
        return (f'Final Zero {brand.APP_VERSION}\nQt {qVersion()}\nPython {platform.python_version()}\n'
                f'Platform: {platform.system()} {platform.release()}\n'
                f'Runtime: {"packaged" if getattr(sys, "frozen", False) else "source"}\n'
                f'Config: {self.config_path}\nArchive: {self.archive_dir}\nHistory: {self.log_path}\n'
                f'Demo mode: {self.sandbox_root is not None}\n'
                'All user interfaces use Qt/PySide6. Operations run on background workers.')

    def explorer_state(self):
        import shell_context_menu
        return {'config': shell_context_menu.load_config(),
                'packaged': bool(getattr(sys, 'frozen', False)), 'demo': self.sandbox_root is not None}

    def explorer_install(self, config):
        self.system_changes_allowed()
        if not getattr(sys, 'frozen', False):
            raise ValueError('Install Explorer commands from the packaged Final Zero app, so Windows can launch it without Python.')
        import shell_context_menu
        previous = shell_context_menu.load_config()
        shell_context_menu.uninstall_all(previous)
        installed = shell_context_menu.install_all(sys.executable, config)
        shell_context_menu.save_config(config)
        return {'message': f'{len(installed)} Final Zero Explorer command(s) installed.', 'config': config}

    def explorer_remove(self):
        self.system_changes_allowed()
        import shell_context_menu
        shell_context_menu.uninstall_all()
        return {'message': 'Final Zero Explorer commands removed.', 'config': shell_context_menu.load_config()}
