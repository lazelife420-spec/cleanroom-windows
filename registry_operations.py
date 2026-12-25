"""Export-first, journaled registry changes shared by the native tools.

Failed deletes retain their backups. No registry change is attempted until
its nonempty export and recovery intent have been flushed to disk.
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from uuid import uuid4

import cleanup_log_io


class WindowsRegistry:
    def scan(self, options, cancel=None):
        import registry_health
        rows = []
        for name, default, scan in (('startup', True, registry_health.scan_dead_startup_refs),
                                   ('app_paths', True, registry_health.scan_broken_app_paths),
                                   ('uninstall', False, registry_health.scan_orphaned_uninstall_entries)):
            if cancel is not None and cancel.is_set():
                break
            if options.get(name, default):
                rows.extend(scan())
        return rows

    def restore(self, export):
        import uninstaller
        return uninstaller.restore_registry_export(export)

    def export(self, target, destination):
        import registry_health
        import uninstaller
        if target.get('value_name') is not None:
            return registry_health.export_value(target['hive'], target['key'], target['value_name'], destination)
        return uninstaller.export_registry_key(f'{target["hive"]}\\{target["key"]}', destination)

    def delete(self, target):
        import registry_health
        import uninstaller
        if target.get('value_name') is not None:
            return registry_health.delete_value(target['hive'], target['key'], target['value_name'])
        return uninstaller.delete_registry_key(f'{target["hive"]}\\{target["key"]}')


def target_path(target):
    path = f'{target["hive"]}\\{target["key"]}'
    if target.get('value_name') is not None:
        path += f' :: {target["value_name"]}'
    return path


def archive_targets(targets, archive_dir, log_file, *, gateway=None, reason='broken-registry'):
    gateway = gateway or WindowsRegistry()
    root = Path(archive_dir)
    entries, removed, failed = [], [], []
    with cleanup_log_io.ActionJournal(log_file) as journal:
        root.mkdir(parents=True, exist_ok=True)
        for target in targets:
            safe = re.sub(r'[^A-Za-z0-9_.-]+', '_', target.get('display') or target['key'])[-80:]
            out = root / f'{uuid4().hex}_{safe}.reg'
            try:
                with out.open('xb'):
                    pass
                if not gateway.export(target, out) or not out.is_file() or out.stat().st_size == 0:
                    raise OSError('Registry export failed. The registry was not changed.')
                with out.open('r+b') as handle:
                    os.fsync(handle.fileno())
            except Exception as error:
                out.unlink(missing_ok=True)
                failed.append({'target': target, 'error': str(error), 'backup': None})
                continue
            entry = {'src': 'REGISTRY::' + target_path(target), 'dest': str(out),
                     'size': out.stat().st_size, 'when': datetime.now().isoformat(),
                     'action': 'archived', 'kind': 'registry', 'reason': target.get('reason', reason),
                     'mutation_status': 'pending'}
            journal.stage(entry)
            try:
                if not gateway.delete(target):
                    raise PermissionError('Registry change failed; administrator rights may be required. Backup retained.')
            except Exception as error:
                entry['mutation_status'] = 'failed'
                failed.append({'target': target, 'error': str(error), 'backup': str(out)})
            else:
                entry['mutation_status'] = 'removed'
                removed.append(entry)
            entries.append(entry)
        journal.commit(entries)
    return {'entries': entries, 'removed': removed, 'failed': failed}
