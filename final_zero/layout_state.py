"""Per-profile pane proportions, independent of cleanup settings and the registry."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QSplitter


class LayoutMemory(QObject):
    """Remember user-adjusted list/inspector splits without storing hidden zeros.

    Construct after the window's main pages exist. ``restore()`` is also safe
    before the window is shown; visibility events apply saved proportions once
    both panes become available. Programmatic restores never count as edits.
    """

    def __init__(self, window):
        super().__init__(window)
        self.path = Path(window.service.config_path).parent / 'desktop-layout.json'
        self._splitters = {}
        self._watched = set()
        self._restoring = False
        self._dirty = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(350)
        self._timer.timeout.connect(self.flush)
        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.timeout.connect(self.restore)
        for index in range(window.pages.count()):
            page = window.pages.widget(index)
            name = getattr(page, 'page_title', None)
            splitter = getattr(page, 'splitter', None)
            if not isinstance(name, str) or not isinstance(splitter, QSplitter) or splitter.count() != 2:
                continue
            self._splitters[name] = splitter
            splitter.splitterMoved.connect(lambda _position, _index, key=name: self._moved(key))
            for widget in (splitter, splitter.widget(0), splitter.widget(1)):
                self._watched.add(widget)
                widget.installEventFilter(self)
        self._values = self._load()
        window.finished.connect(self.flush)
        self._restore_timer.start(0)

    @staticmethod
    def _valid_sizes(value):
        return (isinstance(value, list) and len(value) == 2
                and all(type(size) is int and 0 < size <= 100_000 for size in value))

    def _load(self):
        try:
            if self.path.stat().st_size > 64 * 1024:
                return {}
            data = json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError, UnicodeError):
            return {}
        if not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != 1:
            return {}
        entries = data.get('splitters')
        if not isinstance(entries, dict):
            return {}
        return {name: list(value) for name, value in entries.items()
                if name in self._splitters and self._valid_sizes(value)}

    def eventFilter(self, watched, event):
        if watched in self._watched and event.type() == QEvent.Type.Show:
            self._restore_timer.start(0)
        return super().eventFilter(watched, event)

    def restore(self):
        """Apply positive saved proportions only when both panes are visible."""
        self._restore_timer.stop()
        if self._restoring:
            return
        self._restoring = True
        try:
            for name, sizes in self._values.items():
                splitter = self._splitters[name]
                if splitter.isVisible() and all(not splitter.widget(i).isHidden() for i in range(2)):
                    splitter.setSizes(sizes)
        finally:
            self._restoring = False

    def _moved(self, name):
        if self._restoring:
            return
        splitter = self._splitters[name]
        if not splitter.isVisible() or any(splitter.widget(i).isHidden() for i in range(2)):
            return
        sizes = splitter.sizes()
        if self._valid_sizes(sizes) and self._values.get(name) != sizes:
            self._values[name] = sizes
            self._dirty = True
            self._timer.start()

    def flush(self):
        """Atomically save a real resize; unavailable profiles remain harmless."""
        self._timer.stop()
        if not self._dirty:
            return False
        temporary = None
        try:
            fd, name = tempfile.mkstemp(prefix='.desktop-layout-', suffix='.tmp', dir=self.path.parent)
            temporary = Path(name)
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump({'version': 1, 'splitters': self._values}, stream, indent=2, sort_keys=True)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        except OSError:
            return False
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
        self._dirty = False
        return True
