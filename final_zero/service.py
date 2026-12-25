"""Application operations, independent of any GUI toolkit.

No work starts on import. The UI schedules these methods on worker threads.
The CLI and native desktop share the same cleanup engine.
"""
from __future__ import annotations

import os
import tempfile
from datetime import datetime
from pathlib import Path

import archive_custody
import brand
import cleanup_log_io
import main as engine
import proof
import receipts
import restore
from final_zero.advanced_service import AdvancedService


def stamp():
    return datetime.now().isoformat(timespec='seconds')


class FinalZeroService(AdvancedService):
    def __init__(self, config_path=None, *, sandbox_root=None, registry_gateway=None, scheduler=None):
        self.sandbox_root = Path(sandbox_root).resolve() if sandbox_root is not None else None
        self.config_path = Path(config_path or engine.DEFAULT_CONFIG)
        if not self.config_path.exists():
            if config_path is not None:
                raise FileNotFoundError(f'Configuration does not exist: {self.config_path}')
            engine.generate_default_config(self.config_path)
        try:
            self.config = engine.load_config(self.config_path)
        except (SystemExit, OSError, UnicodeError) as error:
            raise ValueError(
                f'Could not read the Final Zero settings file:\n{self.config_path}\n\n'
                f'{error}\n\nThe existing file has not been replaced. '
                'Check that it is readable and contains valid YAML or JSON settings.') from error
        if not isinstance(self.config, dict):
            raise ValueError('The Final Zero configuration must contain settings.')
        self.init_advanced(registry_gateway, scheduler)

    def _check_scope(self, paths):
        if self.sandbox_root is not None and any(
                not Path(p).resolve().is_relative_to(self.sandbox_root) for p in paths):
            raise ValueError('Demo mode is limited to its temporary workspace. Launch without --demo to use your own folders.')

    @property
    def log_path(self):
        return Path(self.config.get('log_file') or self.config_path.parent / 'cleanup_log.json')

    @property
    def archive_dir(self):
        return Path(self.config.get('archive_dir') or brand.user_data_dir() / 'archive')

    def scan(self, cancel, progress):
        self._check_scope(self.config.get('paths', []))
        latest = {}

        def report(value):
            latest.update(value)
            progress(value)

        scan = engine.scan_candidates_fast if self.config.get('performance_scan') else engine.scan_candidates
        items = scan(dict(self.config), cancel_check=cancel.is_set, on_progress=report)
        return {'items': items, 'stopped': cancel.is_set(), 'progress': latest, 'when': stamp()}

    def clear_caches(self):
        import performance_engine
        for name in ('performance_cache', 'dedupe_cache', 'benchmark_cache'):
            performance_engine.clear_scan_cache(engine.user_config_dir() / name)
        return 'Scanner caches cleared. The next scan will rebuild metadata.'

    def benchmark(self, cancel):
        import json
        import time
        import performance_engine as pe
        paths = self.config.get('paths', [])
        self._check_scope(paths)
        perf = self.config.get('performance', {})
        cache = engine.user_config_dir() / 'benchmark_cache'
        pe.clear_scan_cache(cache)
        options = pe.ScanOptions(max_workers=int(perf.get('max_workers', 0)),
                                memory_limit_mb=int(perf.get('memory_limit_mb', 512)),
                                skip_paths=(str(self.archive_dir), str(cache)))
        scanner = pe.PerformanceEngine(cache_dir=cache, options=options)
        result = {}
        def include(info):
            if cancel.is_set():
                scanner.cancel()
                return False
            return True
        for mode in ('First pass', 'Incremental pass'):
            if cancel.is_set():
                break
            started = time.monotonic()
            count = sum(1 for _ in scanner.incremental_scan(paths, file_filter=include, include_unchanged=True))
            result[mode] = {'files': count, 'elapsed_ms': round((time.monotonic() - started) * 1000, 1)}
        result['stopped'] = cancel.is_set()
        return json.dumps(result, indent=2)

    def snapshot(self, verify=False):
        import stat

        actions = cleanup_log_io.read_entries(self.log_path)
        tracked, active = [], {}
        for e in actions:
            dest, src = e.get('dest') or '', e.get('src') or ''
            if not src or not dest:
                continue
            identity = os.path.normcase(dest)
            if e.get('action') in ('restore', 'prune'):
                if e.get('ok', True):
                    for index in active.pop(identity, []):
                        tracked[index]['state'] = 'Restored' if e['action'] == 'restore' else 'Deleted from archive'
                continue
            if e.get('action') in ('deleted', 'trashed'):
                continue
            row = dict(e, state='Pending check', restorable=False,
                       name=Path(src).name if not src.startswith('REGISTRY::') else src.removeprefix('REGISTRY::'))
            active.setdefault(identity, []).append(len(tracked))
            tracked.append(row)
        live = []
        for indices in active.values():
            # A single destination cannot represent several independently
            # restorable copies, including duplicated legacy rows.
            conflicting = len(indices) > 1
            for index in indices:
                row = tracked[index]
                path = Path(row['dest'])
                state = 'Destination conflict' if conflicting else 'Available'
                try:
                    info = path.lstat()
                    kind = str(row.get('kind') or '').lower()
                    is_file = stat.S_ISREG(info.st_mode)
                    is_directory = stat.S_ISDIR(info.st_mode)
                    typed = bool(row.get('event_id')) or kind in ('file', 'registry', 'directory')
                    changed = path.is_symlink() or getattr(path, 'is_junction', lambda: False)()
                    if kind == 'directory':
                        changed |= not is_directory
                    elif typed:
                        changed |= not is_file
                    else:
                        # Old logs did not distinguish ordinary files from
                        # leftover directories. Keep both compatible.
                        changed |= not (is_file or is_directory)
                    if typed and is_file:
                        changed |= info.st_size != int(row['size'])
                    if not row['src'].startswith('REGISTRY::'):
                        original = Path(row['src'])
                        changed |= os.path.normcase(os.path.abspath(original)) == os.path.normcase(os.path.abspath(path))
                        if not changed and original.exists():
                            changed |= path.samefile(original)
                    if changed and not conflicting:
                        state = 'Archive copy changed'
                except FileNotFoundError:
                    if not conflicting:
                        state = 'Archive copy missing'
                except (OSError, ValueError, TypeError, KeyError):
                    if not conflicting:
                        state = 'Archive copy changed'
                row['state'] = state
                row['restorable'] = state == 'Available'
                live.append(row)
        records = list(reversed(tracked))
        available = [e for e in records if e['restorable']]
        latest = receipts.latest_receipt()
        custody = None
        if verify:
            # Use the same eligibility decision for the proof summary and
            # Restore button. A changed file must never appear verified just
            # because a filesystem object remains at its old pathname.
            custody = proof.verify_entries([r for r in live if r['restorable']])
            invalid = [r for r in live if not r['restorable']]
            custody['total'] += len(invalid)
            custody['missing'] += len(invalid)
            custody['missing_items'].extend(r['src'] for r in invalid)
        return {'actions': list(reversed(actions)), 'records': records,
                'available_count': len(available),
                'archived_bytes': sum(int(e.get('size') or 0) for e in available),
                'latest_receipt': latest, 'custody': custody,
                'last_archive': next((e.get('when') for e in reversed(actions)
                                      if e.get('action') == 'archived'), None)}

    def preview(self, items):
        rows = [dict(src=c['path'], dest=str(self.archive_dir / Path(c['path']).name),
                     size=c.get('size', 0), reason=c.get('reason', 'reviewed')) for c in items[:500]]
        return (f'PREVIEW ONLY — no files have moved. {len(items):,} file(s) checked.\n'
                + (f'File list shows the first 500 of {len(items):,} checked files.\n' if len(items) > 500 else '') +
                'Existing archive names are made unique when the operation runs.\n\n'
                + receipts.format_receipt(rows, itemized=True, preview=True))

    def archive(self, items, dedupe=False):
        self._check_scope([c['path'] for c in items] + [self.archive_dir, self.log_path])
        before = proof.disk_free(proof.volume_of(self.archive_dir))
        keep, duplicates = engine.dedupe_candidates(items) if dedupe else (items, [])
        moved, failed = engine.apply_actions(keep, self.config, self.archive_dir, return_failures=True)
        if duplicates:
            dup_log, dup_failed = engine.move_duplicates(duplicates, self.archive_dir, self.config, return_failures=True)
            moved.extend(dup_log)
            failed.extend(dup_failed)
        evidence = proof.build_proof(before, proof.disk_free(proof.volume_of(self.archive_dir)), moved)
        receipt, warning = None, ''
        if moved:
            try:
                receipt = receipts.write_receipt(moved, proof=evidence)
            except OSError as e:
                warning = f'Files are recorded in history, but the receipt could not be saved: {e}'
        return {'moved': moved, 'failed': failed, 'proof': evidence,
                'receipt': receipt, 'warning': warning, 'snapshot': self.snapshot()}

    def restore(self, records):
        import stat

        records = list(records)
        self._check_scope([p for r in records for p in (r['src'], r['dest'])])
        def selection_from(snapshot):
            available = {(r['src'], r['dest']): r for r in snapshot['records'] if r['restorable']}
            chosen, seen = [], set()
            for row in records:
                key = row['src'], row['dest']
                current = available.get(key)
                if key in seen or current is None or any(
                    row.get(field) and row[field] != current.get(field) for field in ('event_id', 'when')):
                    raise ValueError('This restore selection is stale, changed, or ambiguous. Refresh and review it again.')
                seen.add(key)
                chosen.append(current)
            return chosen

        selection_from(self.snapshot())
        results, log = [], []
        with cleanup_log_io.ActionJournal(self.log_path) as journal:
            # Another Final Zero process may have restored, pruned, or reused a
            # destination while this request was waiting for the history lock.
            chosen = selection_from(self.snapshot())
            for row in chosen:
                src, dest = row['src'], row['dest']
                entry = {'action': 'restore', 'src': src, 'dest': dest, 'ok': True, 'when': stamp()}
                try:
                    # Repeat cheap file/type checks immediately before each
                    # mutation; an outside writer does not obey our log lock.
                    path = Path(dest)
                    info = path.lstat()
                    kind = str(row.get('kind') or '').lower()
                    typed = bool(row.get('event_id')) or kind in ('file', 'registry', 'directory')
                    changed = path.is_symlink() or getattr(path, 'is_junction', lambda: False)()
                    if kind == 'directory':
                        changed |= not stat.S_ISDIR(info.st_mode)
                    elif typed:
                        changed |= not stat.S_ISREG(info.st_mode)
                    else:
                        changed |= not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode))
                    if typed and stat.S_ISREG(info.st_mode):
                        changed |= info.st_size != int(row['size'])
                    if changed:
                        raise ValueError('Archive copy changed before restore. Nothing was moved for this item.')
                    journal.stage(entry)
                    if src.startswith('REGISTRY::'):
                        ok, message = self.registry_gateway.restore(dest)
                    else:
                        ok, message = restore.restore_one(src, dest, apply=True)
                except (OSError, ValueError, TypeError, KeyError) as error:
                    ok, message = False, str(error)
                results.append({'item': row, 'ok': ok, 'message': message})
                if ok:
                    log.append(entry)
            journal.commit(log)
        return {'results': results, 'snapshot': self.snapshot()}

    def delete(self, items, *, permanent=False):
        """Delete only the reviewed files; a recycle request never falls back to unlink."""
        self._check_scope([c['path'] for c in items] + [self.log_path])
        if not permanent and engine.send2trash is None:
            raise RuntimeError('The Recycle Bin service is unavailable. No files were deleted.')
        if any(c.get('mtime_ns') is None and c.get('modified') is None for c in items):
            raise ValueError('Scan or add the files again before deleting them.')
        import delete_safety
        safe, protected = delete_safety.filter_deletable_paths(items)
        archive_items = [c for c in safe if Path(c['path']).resolve().is_relative_to(self.archive_dir.resolve())]
        safe = [c for c in safe if c not in archive_items]
        config = dict(self.config, force_permanent_delete=permanent)
        done, failed = engine.apply_actions(safe, config, self.archive_dir,
                                           permanent_delete=True, return_failures=True)
        failed.extend({'item': c, 'error': 'Protected system or credential path. It was not deleted.'} for c in protected)
        failed.extend({'item': c, 'error': 'Use Archive / restore to review deletion of an archived copy.'} for c in archive_items)
        receipt, warning = None, ''
        if done:
            try:
                receipt = receipts.write_receipt(done)
            except OSError as error:
                warning = f'Deletion is recorded in Activity; the receipt could not be saved: {error}'
        return {'moved': done, 'failed': failed, 'receipt': receipt, 'warning': warning,
                'snapshot': self.snapshot(), 'permanent': permanent}

    def preview_prune(self, records):
        """Review only current, unambiguous copies inside the configured archive."""
        import hashlib
        import json
        import stat
        from bisect import bisect_left

        self._check_scope([self.archive_dir, self.log_path])
        archive = self.archive_dir.resolve()
        current = self.snapshot()['records']
        def normalize(value):
            return os.path.normcase(os.path.abspath(str(value)))
        by_dest = {}
        for item in current:
            if item.get('restorable'):
                by_dest.setdefault(normalize(item['dest']), []).append(item)
        destinations = sorted(by_dest)

        def root_stat(path):
            value = path.stat(follow_symlinks=False)
            return [value.st_dev, value.st_ino, value.st_mode, value.st_size,
                    value.st_mtime_ns, value.st_ctime_ns]

        def fingerprint(path):
            digest = hashlib.sha256()
            total = 0
            stack = [path]
            while stack:
                node = stack.pop()
                if node.is_symlink() or getattr(node, 'is_junction', lambda: False)():
                    raise ValueError('Archive contains a link or junction; review it outside deletion.')
                values = root_stat(node)
                digest.update(json.dumps([str(node.relative_to(path)), values]).encode('utf-8'))
                if stat.S_ISREG(values[2]):
                    total += values[3]
                elif stat.S_ISDIR(values[2]):
                    with os.scandir(node) as stream:
                        children = sorted((Path(e.path) for e in stream), key=lambda p: p.name.casefold())
                    stack.extend(reversed(children))
                else:
                    raise ValueError('Archive contains an unsupported filesystem object.')
            return digest.hexdigest(), total

        rows, eligible, skipped, seen = [], [], [], set()
        for selected in records:
            row = dict(selected, eligible=False, state='Skipped')
            destination = str(selected.get('dest') or '')
            row['dest'] = destination
            try:
                if not destination:
                    raise ValueError('No archive destination is recorded.')
                key = normalize(destination)
                if key in seen:
                    raise ValueError('Duplicate selection; this archive copy is already included.')
                seen.add(key)
                candidates = by_dest.get(key, [])
                if len(candidates) != 1:
                    raise ValueError('Archive selection is stale, missing, or has conflicting history.')
                recorded = candidates[0]
                if normalize(selected.get('src') or '') != normalize(recorded['src']):
                    raise ValueError('Original path does not match current archive history.')
                for field in ('event_id', 'when'):
                    if selected.get(field) and selected[field] != recorded.get(field):
                        raise ValueError('Archive selection is from an older operation. Refresh and review it again.')
                path = Path(recorded['dest'])
                if any(p.is_symlink() or getattr(p, 'is_junction', lambda: False)()
                       for p in (path, *path.parents)):
                    raise ValueError('Links and junctions are not eligible for archive deletion.')
                resolved = path.resolve()
                if resolved == archive or not resolved.is_relative_to(archive):
                    raise ValueError('Destination is outside the configured archive, or is the archive root.')
                source = str(recorded['src'])
                if not source.startswith('REGISTRY::'):
                    original = Path(source)
                    if original.resolve() == resolved or (original.exists() and path.samefile(original)):
                        raise ValueError('Refuses to delete an original live path.')
                    if resolved.is_dir() and original.resolve().is_relative_to(resolved):
                        raise ValueError('Archive folder contains its recorded original live path.')
                if not path.exists():
                    raise ValueError('Archive copy is missing.')
                if path.is_dir():
                    prefix = key.rstrip(os.sep) + os.sep
                    nested = bisect_left(destinations, prefix)
                    if nested < len(destinations) and destinations[nested].startswith(prefix):
                        raise ValueError('Folder contains another tracked archive item; review its items separately.')
                signature, size = fingerprint(path)
                if recorded.get('size') is not None and size != int(recorded['size']):
                    raise ValueError('Archive copy changed size since it was recorded. Review it before deleting.')
                if selected.get('_prune_stat') and selected['_prune_stat'] != signature:
                    raise ValueError('Archive copy changed after the deletion review. Review it again.')
                row = dict(recorded, eligible=True, state='Eligible', size=size,
                           _prune_stat=signature, _prune_root_stat=root_stat(path),
                           prune_reason='Recorded archive copy; permanent deletion removes its restore path.')
                eligible.append(row)
            except (OSError, ValueError, TypeError) as error:
                row['prune_reason'] = str(error)
                row['reason'] = str(error)
                skipped.append(row)
            rows.append(row)
        return {'rows': rows, 'selected_count': len(rows), 'eligible': eligible, 'skipped': skipped,
                'eligible_count': len(eligible), 'skipped_count': len(skipped),
                'bytes': sum(row['size'] for row in eligible)}

    def prune(self, records):
        """Recheck reviewed copies and durably journal each prune before removal."""
        records = list(records)
        preflight = self.preview_prune(records)
        pruned, skipped, log = [], [], []
        if preflight['eligible']:
            with cleanup_log_io.ActionJournal(self.log_path) as journal:
                # The journal owns the cross-process history lock during revalidation
                # and mutation; no second writer can restore these entries mid-batch.
                review = self.preview_prune(records)
                skipped.extend(review['skipped'])
                for row in review['eligible']:
                    path = Path(row['dest'])
                    try:
                        info = path.stat(follow_symlinks=False)
                        actual = [info.st_dev, info.st_ino, info.st_mode, info.st_size,
                                  info.st_mtime_ns, info.st_ctime_ns]
                        if actual != row['_prune_root_stat']:
                            raise ValueError('Archive copy changed during deletion. Review it again.')
                        entry = {'action': 'prune', 'src': row['src'], 'dest': row['dest'],
                                 'size': row['size'], 'kind': 'directory' if path.is_dir() else 'file',
                                 'reason': 'prune-archive', 'when': stamp(), 'ok': True}
                        journal.stage(entry)
                        if not archive_custody._remove_archive_path(path):
                            raise ValueError('Archive copy is no longer available.')
                        log.append(entry)
                        pruned.append({k: entry[k] for k in ('src', 'dest', 'size', 'reason')})
                    except (OSError, ValueError) as error:
                        skipped.append(dict(row, eligible=False, state='Skipped',
                                            reason=str(error), prune_reason=str(error)))
                journal.commit(log)
        else:
            skipped.extend(preflight['skipped'])
        total = sum(row['size'] for row in pruned)
        receipt, warning = None, ''
        if pruned:
            try:
                receipt = receipts.write_prune_receipt(pruned, bytes_pruned=total)
            except OSError as error:
                warning = f'Deletion is recorded in Activity; the receipt could not be saved: {error}'
        return {'pruned': pruned, 'skipped': skipped, 'bytes_pruned': total,
                'receipt_path': receipt, 'warning': warning, 'dry_run': False,
                'snapshot': self.snapshot()}

    def save_settings(self, updates):
        config = dict(self.config, **updates)
        paths = [str(Path(p).expanduser().resolve()) for p in config.get('paths', []) if str(p).strip()]
        if not paths or any(not Path(p).is_dir() for p in paths):
            raise ValueError('Choose at least one existing scan folder.')
        archive = Path(config['archive_dir']).expanduser().resolve()
        self._check_scope(paths + [archive])
        if any(Path(p) == archive for p in paths):
            raise ValueError('The archive cannot also be a scan location.')
        config.update(paths=list(dict.fromkeys(paths)), archive_dir=str(archive))
        import yaml
        fd, temp = tempfile.mkstemp(dir=self.config_path.parent, prefix='final-zero-config-', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                yaml.safe_dump(config, stream, sort_keys=False)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.config_path)
        finally:
            Path(temp).unlink(missing_ok=True)
        self.config = config
        return config

    def startup(self):
        import startup_manager
        import startup_manager_admin
        data = startup_manager.list_startup_entries()
        rows = []
        for group in ('folders', 'registry', 'tasks'):
            for e in data.get(group, []):
                state = str(e.get('status') or ('Enabled' if e.get('enabled', True) else 'Disabled'))
                row = dict(e, state=state, kind=group)
                row['detail'] = e.get('command') or e.get('path') or e.get('task_name') or e.get('name', '')
                rows.append(row)
        def identity(entry):
            hive = str(entry.get('hive', '')).casefold()
            hive = {'2147483649': 'hkey_current_user', '2147483650': 'hkey_local_machine'}.get(hive, hive)
            return hive, str(entry.get('key', '')).casefold(), str(entry.get('name', '')).casefold()

        live_entries = {identity(e) for e in data.get('registry', [])}
        for entry in startup_manager_admin.list_disabled():
            still_active = identity(entry) in live_entries
            rows.append(dict(entry,
                state='Backup retained · entry still active' if still_active else 'Disabled',
                kind='recovery' if still_active else 'disabled', detail=entry.get('command', '')))
        return rows

    def set_startup_enabled(self, row, enabled):
        if self.sandbox_root is not None:
            raise ValueError('Windows startup changes are disabled in demo mode.')
        import startup_manager_admin as admin
        hive = str(row.get('hive', ''))
        hive = {'2147483649': 'HKEY_CURRENT_USER', '2147483650': 'HKEY_LOCAL_MACHINE'}.get(hive, hive)
        if enabled and row.get('kind') == 'disabled':
            ok, message = admin.restore_disabled(row['name'], hive, key_path=row.get('key'),
                                                 expected_record=dict(row, hive=hive))
        elif not enabled and row.get('kind') == 'registry' and row.get('key', '').lower().endswith('currentversion\\run'):
            ok, message = admin.disable_registry_run(row['name'], hive, key_path=row['key'],
                expected_command=row.get('command'))
        else:
            raise ValueError('This startup source must be managed through its Windows settings.')
        if not ok:
            raise RuntimeError(message)
        return {'message': message, 'rows': self.startup()}

    def programs(self):
        import uninstaller
        return uninstaller.list_installed_programs()

    def _program_queue(self):
        from final_zero.program_queue import ProgramQueue
        import uninstaller
        if not hasattr(self, '_program_removal_queue'):
            self._program_removal_queue = ProgramQueue(
                self.config_path.parent / 'program-removal-queue.json', inventory=self.programs,
                registration_lookup=uninstaller.read_program_registration)
        return self._program_removal_queue

    def program_inventory(self):
        return {'rows': self.programs(), 'queue': self._program_queue().snapshot()}

    def prepare_program_queue(self, rows):
        if self.sandbox_root is not None:
            raise ValueError('Program uninstall is disabled in demo mode.')
        return self._program_queue().prepare(rows)

    def saved_program_queue(self):
        return self._program_queue().snapshot()

    def run_program_queue(self, cancel, progress):
        if self.sandbox_root is not None:
            raise ValueError('Program uninstall is disabled in demo mode.')
        return self._program_queue().run(cancel, progress)

    def retry_program_queue(self, item_ids):
        if self.sandbox_root is not None:
            raise ValueError('Program uninstall is disabled in demo mode.')
        return self._program_queue().retry(item_ids)

    def program_guidance(self, row):
        import program_advice
        advice = program_advice.analyze_program(row)
        return '\n\n'.join(advice[key] for key in ('what_is', 'what_does', 'need', 'uninstaller_note'))

    def uninstall(self, row):
        if self.sandbox_root is not None:
            raise ValueError('Program uninstall is disabled in demo mode.')
        import uninstaller
        code, message = uninstaller.run_uninstall(row, quiet=False)
        if code not in (0, 1641, 3010):
            raise RuntimeError(message)
        return {'message': message, 'rows': self.programs(), 'program': row}

    def find_leftovers(self, program, cancel=None):
        if self.sandbox_root is not None:
            raise ValueError('System leftover scans are disabled in demo mode.')
        import uninstaller
        from final_zero.advanced_service import safe_force_directory, _force_directory_snapshot
        folders = uninstaller.find_leftovers(program['name'], publisher=program.get('publisher', ''))
        rows = []
        for folder in folders:
            if cancel is not None and cancel.is_set():
                break
            if not safe_force_directory(folder):
                continue
            signature, size = _force_directory_snapshot(folder)
            rows.append({'name': Path(folder).name, 'path': folder,
                         'size': size, '_folder_fingerprint': signature, 'reason': 'Leftover name match'})
        return {'program': program, 'rows': rows}

    @staticmethod
    def _validate_leftover_review(rows):
        from final_zero.advanced_service import _force_directory_snapshot
        for row in rows:
            expected = row.get('_folder_fingerprint')
            if expected:
                try:
                    signature, _ = _force_directory_snapshot(row['path'])
                except (OSError, ValueError) as error:
                    raise ValueError('A leftover folder changed or became unavailable. Scan leftovers again.') from error
                if signature != expected:
                    raise ValueError('A leftover folder changed after review. Scan leftovers again before processing it.')

    def archive_leftovers(self, rows):
        self._check_scope([r['path'] for r in rows] + [self.archive_dir])
        self._validate_leftover_review(rows)
        from final_zero.advanced_service import safe_force_directory
        if any(not safe_force_directory(r['path']) for r in rows):
            raise ValueError('A selected folder is protected. Nothing was moved.')
        import uninstaller
        moved = uninstaller.archive_leftovers([r['path'] for r in rows], self.archive_dir, self.log_path)
        successful = {e['src'] for e in moved}
        receipt, warning = self._receipt_after_action(moved)
        return {'moved': moved, 'failed': [r for r in rows if r['path'] not in successful],
                'receipt': receipt, 'warning': warning, 'snapshot': self.snapshot()}

    def delete_leftovers(self, rows):
        self._check_scope([r['path'] for r in rows] + [self.log_path])
        self._validate_leftover_review(rows)
        from final_zero.advanced_service import safe_force_directory
        from directory_cleanup import delete_directories
        done, failed = delete_directories([r['path'] for r in rows], self.log_path, allowed=safe_force_directory)
        receipt, warning = self._receipt_after_action(done)
        return {'moved': done, 'failed': failed, 'receipt': receipt, 'warning': warning,
                'snapshot': self.snapshot()}
