"""Bounded local navigation messages for one desktop instance per configuration."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QLocalSocket

TABS = ('home', 'cleaner', 'archive', 'activity', 'startup', 'programs', 'registry', 'schedule', 'settings')
MAX_MESSAGE_BYTES = 256


def instance_identity(data_dir, config_path, default_config):
    data = Path(data_dir).resolve()
    def canonical(path):
        return os.path.normcase(str(Path(path).resolve()))

    identity = str(data).casefold()
    default = canonical(config_path) == canonical(default_config)
    if not default:
        identity += '\0' + canonical(config_path)
    suffix = hashlib.sha256(identity.encode('utf-8')).hexdigest()[:16]
    lock_name = 'qt-desktop.lock' if default else f'qt-desktop-{suffix}.lock'
    return data / lock_name, 'FinalZero.Qt.' + suffix


def activation_message(tab=None):
    if tab is not None and tab not in TABS:
        raise ValueError('Unknown Final Zero workspace.')
    return (json.dumps({'version': 1, 'tab': tab}, separators=(',', ':')) + '\n').encode('ascii')


def forward_activation(server_name, tab=None):
    socket = QLocalSocket()
    socket.connectToServer(server_name)
    if not socket.waitForConnected(500):
        return False
    socket.write(activation_message(tab))
    if socket.bytesToWrite():
        socket.waitForBytesWritten(500)
    if not socket.bytesAvailable():
        socket.waitForReadyRead(1000)
    accepted = bytes(socket.readAll()) == b'ok\n'
    socket.disconnectFromServer()
    return accepted


class ActivationInbox(QObject):
    """Read complete messages before navigating; partial clients cannot block Qt."""
    def __init__(self, server, activate):
        super().__init__(server)
        self.server = server
        self.activate = activate
        self.buffers = {}
        server.newConnection.connect(self._accept)

    def _accept(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            self.buffers[socket] = bytearray()
            timer = QTimer(socket)
            timer.setSingleShot(True)
            timer.timeout.connect(lambda s=socket: self._close(s))
            timer.start(1500)
            socket.readyRead.connect(lambda s=socket: self._read(s))
            socket.disconnected.connect(lambda s=socket: self._close(s))
            self._read(socket)

    def _close(self, socket):
        if socket not in self.buffers:
            return
        self.buffers.pop(socket)
        socket.abort()
        socket.deleteLater()

    def _read(self, socket):
        buffer = self.buffers.get(socket)
        if buffer is None:
            return
        buffer.extend(bytes(socket.read(MAX_MESSAGE_BYTES + 1 - len(buffer))))
        if len(buffer) > MAX_MESSAGE_BYTES:
            self._close(socket)
            return
        if bytes(buffer) == b'show':  # Compatibility with an older launcher.
            tab = None
        elif b'\n' in buffer:
            try:
                message = json.loads(buffer)
                if not isinstance(message, dict) or message.get('version') != 1:
                    raise ValueError('Unknown activation message.')
                tab = message.get('tab')
                if tab is not None and tab not in TABS:
                    raise ValueError('Unknown workspace.')
            except (ValueError, TypeError, UnicodeError):
                self._close(socket)
                return
        else:
            return
        self.buffers[socket] = None
        self.activate(tab)
        socket.write(b'ok\n')
        socket.flush()
        socket.disconnectFromServer()
