"""Explicit local sampling/export with bounded IO and no process-memory capture."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import threading


FIELDS = ('sample_utc', 'pid', 'created', 'name', 'executable', 'username', 'ppid',
          'cpu_percent', 'rss', 'read_bps', 'write_bps', 'num_threads', 'num_handles', 'status')


def cell(value):
    if isinstance(value, (dict, list, tuple)):
        value = json.dumps(value, ensure_ascii=False, default=str)
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


def redact_row(row):
    """Redact user profile paths and usernames to prevent accidental privacy leakage."""
    item = dict(row)
    if 'username' in item and item['username']:
        item['username'] = '[REDACTED]'
    if 'executable' in item and item['executable']:
        item['executable'] = re.sub(
            r'([A-Za-z]:[/\\]Users[/\\])[^/\\]+([/\\])',
            r'\1[REDACTED]\2',
            str(item['executable']),
            flags=re.IGNORECASE,
        )
    return item


def export_records(path, rows, *, fields=None, scope='processes', redact_private=False):
    """Never overwrite an existing export without a separate user-selected new name."""
    path = Path(path)
    records = [redact_row(row) for row in rows] if redact_private else list(rows)
    fields = list(fields or dict.fromkeys(key for row in records for key in row))
    with path.open('x', encoding='utf-8-sig' if path.suffix.lower() == '.csv' else 'utf-8', newline='') as stream:
        if path.suffix.lower() == '.json':
            payload = {
                'product': 'Shadow State',
                'publisher': 'The Proof Foundry',
                'captured_utc': datetime.now(timezone.utc).isoformat(),
                'scope': scope,
                'redacted': bool(redact_private),
                'privacy_notice': ('Private username and user path segments were redacted at export time.'
                                   if redact_private else 'Unredacted export; contains local user and path context.'),
                'metric_definitions': {
                    'cpu_percent': '% total machine capacity',
                    'rss': 'bytes (resident set size)',
                    'read_bps': 'bytes/second (delta interval)',
                    'write_bps': 'bytes/second (delta interval)',
                },
                'rows': records,
            }
            json.dump(payload, stream, indent=2, default=str)
        else:
            writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
            writer.writeheader()
            writer.writerows({key: cell(value) for key, value in row.items()} for row in records)
        stream.flush()
        os.fsync(stream.fileno())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {'path': str(path), 'rows': len(records), 'sha256': digest, 'redacted': bool(redact_private)}


class SessionRecorder:
    """One bounded writer; overload is counted, never hidden as continuous sampling."""
    def __init__(self, path, *, max_rows=200_000, max_bytes=64 * 1024 * 1024):
        self.path = Path(path)
        self.stream = self.path.open('x', encoding='utf-8-sig', newline='')
        self.writer = csv.DictWriter(self.stream, fieldnames=FIELDS, extrasaction='ignore')
        self.writer.writeheader()
        self.stream.flush()
        self.mailbox = queue.Queue(maxsize=2)
        self.max_rows, self.max_bytes = max_rows, max_bytes
        self.stop_event = threading.Event()
        self.rows_written = 0
        self.dropped_samples = 0
        self.error = ''
        self.reason = ''
        self.finished = threading.Event()
        self.thread = threading.Thread(target=self._run, name='Shadow State recorder', daemon=True)
        self.thread.start()

    def submit(self, rows):
        if self.stop_event.is_set() or self.finished.is_set():
            return False
        stamp = datetime.now(timezone.utc).isoformat()
        snapshot = [{key: row.get(key) for key in FIELDS if key != 'sample_utc'} | {'sample_utc': stamp} for row in rows[:10_000]]
        try:
            self.mailbox.put_nowait(snapshot)
            return True
        except queue.Full:
            self.dropped_samples += 1
            return False

    def _run(self):
        try:
            while not self.stop_event.is_set() or not self.mailbox.empty():
                try:
                    batch = self.mailbox.get(timeout=.1)
                except queue.Empty:
                    continue
                for row in batch:
                    if self.rows_written >= self.max_rows or self.stream.tell() >= self.max_bytes:
                        self.reason = 'Recording reached its row or size limit.'
                        self.stop_event.set()
                        return
                    self.writer.writerow({key: cell(value) for key, value in row.items()})
                    self.rows_written += 1
                self.stream.flush()
            self.reason = self.reason or 'Recording stopped.'
        except Exception as error:
            self.error = f'{type(error).__name__}: {error}'
        finally:
            try:
                self.stream.flush()
                os.fsync(self.stream.fileno())
            except OSError as error:
                self.error = self.error or str(error)
            self.stream.close()
            self.finished.set()

    def stop(self):
        self.stop_event.set()
