"""Real local-socket navigation and isolated configuration startup checks."""
import time
import subprocess
import sys
import uuid

import pytest
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from final_zero.activation import ActivationInbox, activation_message, instance_identity
from final_zero.service import FinalZeroService
from tests.test_qt_desktop import qt_app as qt_fixture

qt_app = qt_fixture


def settle(app, seconds=.05):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.001)


@pytest.fixture
def activation(qt_app):
    server = QLocalServer()
    name = 'Final Zero.Test.' + uuid.uuid4().hex
    assert server.listen(name)
    received = []
    inbox = ActivationInbox(server, received.append)
    client = QLocalSocket()
    client.connectToServer(name)
    assert client.waitForConnected(500)
    settle(qt_app)
    yield client, received, inbox
    client.abort()
    server.close()
    settle(qt_app)


def test_partial_navigation_is_delivered_once_after_complete_message(activation, qt_app):
    client, received, inbox = activation
    message = activation_message('archive')
    client.write(message[:12])
    client.flush()
    settle(qt_app)
    assert received == []
    client.write(message[12:])
    client.flush()
    settle(qt_app)
    assert received == ['archive']
    assert not inbox.buffers


def test_launcher_message_survives_client_exit(qt_app):
    server = QLocalServer()
    name = 'Final Zero.Test.' + uuid.uuid4().hex
    assert server.listen(name)
    received = []
    inbox = ActivationInbox(server, received.append)
    script = ('import sys; from PySide6.QtCore import QCoreApplication; '
              'from final_zero.activation import forward_activation; '
              'app = QCoreApplication([]); '
              "raise SystemExit(0 if forward_activation(sys.argv[1], 'schedule') else 1)")
    client = subprocess.Popen([sys.executable, '-c', script, name], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 5
        while (client.poll() is None or not received) and time.monotonic() < deadline:
            settle(qt_app, .01)
        assert client.poll() == 0
        assert received == ['schedule']
        assert not inbox.buffers
    finally:
        if client.poll() is None:
            client.kill()
        client.communicate(timeout=2)
        server.close()


@pytest.mark.parametrize('message,expected', [
    (activation_message('schedule'), ['schedule']),
    (activation_message('home'), ['home']),
    (activation_message(), [None]),
    (b'show', [None]),
    (b'{"version":1,"tab":"not-a-page"}\n', []),
    (b'{"version":3,"tab":"archive"}\n', []),
    (b'x' * 300, []),
])
def test_activation_accepts_known_workspaces_and_rejects_invalid_requests(activation, qt_app, message, expected):
    client, received, inbox = activation
    client.write(message)
    client.flush()
    settle(qt_app)
    assert received == expected
    assert not inbox.buffers


def test_config_identity_preserves_default_and_separates_other_configs(tmp_path):
    data = tmp_path / 'profile'
    default = data / 'cleanup_config.yaml'
    default_identity = instance_identity(data, default, default)
    assert default_identity[0] == data / 'qt-desktop.lock'
    assert instance_identity(data, data / 'unused' / '..' / default.name, default) == default_identity
    other = instance_identity(data, tmp_path / 'other.yaml', default)
    assert other[0] != default_identity[0]
    assert other[1] != default_identity[1]
    assert instance_identity(tmp_path / 'different-user', default, default)[1] != default_identity[1]


@pytest.mark.parametrize('payload', [b'paths: [broken', b'\xff\xfe\x00invalid'])
def test_malformed_settings_report_path_without_replacing_file(tmp_path, payload):
    config = tmp_path / 'cleanup_config.yaml'
    config.write_bytes(payload)
    with pytest.raises(ValueError) as error:
        FinalZeroService(config)
    assert str(config) in str(error.value)
    assert 'not been replaced' in str(error.value)
    assert config.read_bytes() == payload
