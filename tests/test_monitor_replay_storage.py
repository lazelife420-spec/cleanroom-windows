"""Local owned-file custody only; no host profile, network, process or service changes."""
import copy
import hashlib
import json
import sys
from types import SimpleNamespace

import pytest

from foundry_monitor.replay import ReplayBuffer
from foundry_monitor import replay_storage as storage


@pytest.fixture
def payload():
    buffer = ReplayBuffer()
    buffer.add_system({'sampled_at': 1.0, 'cpu_percent': 25.0, 'ram_percent': 50.0,
                       'ram_used': 1024, 'ram_total': 2048, 'disk_read_bps': 0.0,
                       'disk_write_bps': 0.0, 'net_recv_bps': 0.0, 'net_sent_bps': None})
    frame = buffer.add_process({'sampled_at': 1.1, 'rows': [
        {'pid': 42, 'created': 100.0, 'name': 'fixture.exe', 'cpu_percent': 20.0,
         'rss': 1024, 'read_bps': 0.0, 'write_bps': 0.0,
         'executable': 'C:/PrivateFixture/secret.exe', 'username': 'PRIVATE_FIXTURE_USER',
         'cmdline': 'PRIVATE_FIXTURE_ARGUMENT', 'environ': {'PRIVATE_FIXTURE_ENV': 'hidden'}}],
         'logical_cpus': 4})
    return buffer.incident(selected_id=frame.id)


def rewrite(path, edit):
    document = json.loads(path.read_text(encoding='utf-8'))
    edit(document)
    body = {key: value for key, value in document.items() if key != 'sha256'}
    document['sha256'] = hashlib.sha256(storage._canonical(body)).hexdigest()
    path.write_bytes(storage._canonical(document))


@pytest.mark.parametrize('exporter', [storage.save_incident, storage.export_report])
def test_roundtrip_preserves_samples_and_verifiable_report(tmp_path, payload, exporter):
    path = tmp_path / 'incident.json'
    result = exporter(path, payload)
    assert storage.load_incident(path) == payload
    assert result['bytes'] == path.stat().st_size
    assert result['sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert result['payload_sha256'] == hashlib.sha256(storage._canonical(payload)).hexdigest()
    document = json.loads(path.read_text())
    report = document['report']
    assert report['selected_id'] == payload['selected_id']
    assert report['analysis']['frame_id'] == payload['selected_id']
    assert report['coverage']['process']['supporting_sample_ids'] == [payload['selected_id']]
    assert report['coverage']['system']['samples'] == 1
    assert 'not causation' in report['limitations'][0]


def test_only_allowlisted_privacy_fields_reach_disk(tmp_path, payload):
    path = tmp_path / 'incident.json'
    storage.save_incident(path, payload)
    text = path.read_text()
    for secret in ('PrivateFixture', 'PRIVATE_FIXTURE_USER', 'PRIVATE_FIXTURE_ARGUMENT', 'PRIVATE_FIXTURE_ENV'):
        assert secret not in text
    assert 'fixture.exe' in text


def test_existing_file_is_untouched(tmp_path, payload):
    path = tmp_path / 'kept.json'
    path.write_bytes(b'KEEP THIS FILE')
    with pytest.raises(FileExistsError):
        storage.save_incident(path, payload)
    assert path.read_bytes() == b'KEEP THIS FILE'
    assert not list(tmp_path.glob('*.partial'))


def test_race_to_destination_cannot_overwrite(tmp_path, payload, monkeypatch):
    path = tmp_path / 'race.json'
    original = storage._commit
    def race(staging, destination):
        destination.write_bytes(b'OTHER WRITER')
        original(staging, destination)
    monkeypatch.setattr(storage, '_commit', race)
    with pytest.raises(FileExistsError):
        storage.save_incident(path, payload)
    assert path.read_bytes() == b'OTHER WRITER'
    assert not list(tmp_path.glob('*.partial'))


@pytest.mark.parametrize('operation', ['flush', 'commit'])
def test_interrupted_write_never_publishes_partial_document(tmp_path, payload, monkeypatch, operation):
    path = tmp_path / 'interrupted.json'
    def fail(*_args):
        raise PermissionError('Fixture failure')
    if operation == 'flush':
        monkeypatch.setattr(storage.os, 'fsync', fail)
    else:
        monkeypatch.setattr(storage, '_commit', fail)
    with pytest.raises(PermissionError):
        storage.save_incident(path, payload)
    assert not path.exists()
    assert not list(tmp_path.glob('*.partial'))


def test_keyboard_interrupt_cleans_owned_staging(tmp_path, payload, monkeypatch):
    def interrupt(*_args):
        raise KeyboardInterrupt()
    monkeypatch.setattr(storage.os, 'fsync', interrupt)
    with pytest.raises(KeyboardInterrupt):
        storage.save_incident(tmp_path / 'interrupt.json', payload)
    assert not list(tmp_path.iterdir())


def test_denied_file_creation_is_surfaced_without_publishing(tmp_path, payload, monkeypatch):
    def denied(_path):
        raise PermissionError('Fixture directory denies creation')
    monkeypatch.setattr(storage, '_private_open', denied)
    with pytest.raises(PermissionError):
        storage.save_incident(tmp_path / 'denied.json', payload)
    assert not list(tmp_path.iterdir())


def test_exclusive_staging_collision_never_deletes_another_file(tmp_path, payload, monkeypatch):
    monkeypatch.setattr(storage, 'uuid4', lambda: SimpleNamespace(hex='collision'))
    other = tmp_path / '.shadow-state-collision.partial'
    other.write_bytes(b'OTHER FILE')
    with pytest.raises(OSError):
        storage.save_incident(tmp_path / 'new.json', payload)
    assert other.read_bytes() == b'OTHER FILE'
    assert not (tmp_path / 'new.json').exists()


def test_checksum_detects_changed_samples(tmp_path, payload):
    path = tmp_path / 'incident.json'
    storage.save_incident(path, payload)
    text = path.read_bytes().replace(b'fixture.exe', b'changed.exe')
    path.write_bytes(text)
    with pytest.raises(ValueError, match='checksum mismatch'):
        storage.load_incident(path)


def test_recomputed_checksum_does_not_make_an_imported_diagnosis_authoritative(tmp_path, payload):
    path = tmp_path / 'incident.json'
    storage.save_incident(path, payload)
    rewrite(path, lambda doc: doc['report']['analysis'].update(summary='This process caused the crash.'))
    with pytest.raises(ValueError, match='supporting samples'):
        storage.load_incident(path)


def test_schema_and_sample_reference_checked_even_with_valid_checksum(tmp_path, payload):
    path = tmp_path / 'incident.json'
    storage.save_incident(path, payload)
    rewrite(path, lambda doc: doc['payload'].update(selected_id='missing:9999'))
    with pytest.raises(ValueError):
        storage.load_incident(path)


def test_report_type_changes_rejected_even_when_python_values_compare_equal(tmp_path, payload):
    path = tmp_path / 'incident.json'
    storage.save_incident(path, payload)
    rewrite(path, lambda doc: doc['report']['coverage']['system'].update(samples=True))
    with pytest.raises(ValueError, match='supporting samples'):
        storage.load_incident(path)


def test_unknown_payload_fields_refused_before_any_output(tmp_path, payload):
    payload = copy.deepcopy(payload)
    payload['unreviewed_diagnosis'] = 'Untrusted statement'
    with pytest.raises(ValueError):
        storage.save_incident(tmp_path / 'incident.json', payload)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('data', [
    b'{"format":1,"format":2}', b'{"value":NaN}', b'{"value":Infinity}',
    b'{"value":1e309}', b'{"value":"\\ud800"}', b'\xff',
    b'[]', b'null', b'{"incomplete":', b'\xef\xbb\xbf{}',
    b'[' * 33 + b'0' + b']' * 33,
])
def test_malformed_or_ambiguous_json_is_rejected(tmp_path, data):
    path = tmp_path / 'invalid.json'
    path.write_bytes(data)
    with pytest.raises(ValueError):
        storage.load_incident(path)


def test_oversized_input_and_output_are_bounded(tmp_path, payload, monkeypatch):
    monkeypatch.setattr(storage, 'MAX_FILE_BYTES', 1024)
    path = tmp_path / 'oversized.json'
    path.write_bytes(b' ' * 1025)
    with pytest.raises(ValueError):
        storage.load_incident(path)
    with pytest.raises(ValueError):
        storage.save_incident(tmp_path / 'too-large.json', payload)
    assert not (tmp_path / 'too-large.json').exists()


def test_relative_and_url_destinations_are_refused(payload):
    for path in ('relative.json', 'https://example.invalid/incident.json'):
        with pytest.raises(ValueError):
            storage.save_incident(path, payload)


@pytest.mark.parametrize('suffix', ['.partial', '.PARTIAL', '.PaRtIaL'])
def test_unpublished_staging_files_are_never_imported_or_selected_as_outputs(tmp_path, payload, suffix):
    published = tmp_path / 'published.ssincident'
    storage.save_incident(published, payload)
    orphan = tmp_path / ('.shadow-state-crashed' + suffix)
    original = published.read_bytes()
    orphan.write_bytes(original)
    with pytest.raises(ValueError, match='reserved'):
        storage.load_incident(orphan)
    assert orphan.read_bytes() == original
    for exporter in (storage.save_incident, storage.export_report):
        for filename in ('new-output' + suffix, suffix):
            target = tmp_path / filename
            with pytest.raises(ValueError, match='reserved'):
                exporter(target, payload)
            assert not target.exists()


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows path/ACL contract')
def test_windows_network_device_and_stream_paths_refused(payload):
    for path in (r'\\server\share\incident.json', r'\\?\C:\incident.json',
                 r'C:\incident.json:stream', r'C:\NUL', r'C:\incident.json.'):
        with pytest.raises(ValueError):
            storage.save_incident(path, payload)


def test_published_file_has_restricted_access(tmp_path, payload):
    path = tmp_path / 'private.json'
    storage.save_incident(path, payload)
    if sys.platform == 'win32':
        import win32security
        descriptor = win32security.GetFileSecurity(str(path),
            win32security.DACL_SECURITY_INFORMATION | win32security.OWNER_SECURITY_INFORMATION)
        dacl = descriptor.GetSecurityDescriptorDacl()
        sids = {win32security.ConvertSidToStringSid(dacl.GetAce(index)[2])
                for index in range(dacl.GetAceCount())}
        owner = win32security.ConvertSidToStringSid(descriptor.GetSecurityDescriptorOwner())
        assert sids <= {owner, 'S-1-3-4', 'S-1-5-18'} and 'S-1-5-18' in sids
        assert descriptor.GetSecurityDescriptorControl()[0] & win32security.SE_DACL_PROTECTED
    else:
        assert path.stat().st_mode & 0o777 == 0o600
    assert storage.load_incident(path) == payload


def test_json_chunk_boundary_preserves_escaped_quote_and_quoted_brackets():
    # The backslash occupies the last character of one depth-scan chunk; the
    # escaped quote begins the next. Brackets inside the string are not nesting.
    prefix = 'x' * (65535 - 2)
    text = '["' + prefix + '\\"' + '[' * 40 + '", {"tail": 1}]'
    assert storage._strict_json(text.encode('utf-8')) == [prefix + '"' + '[' * 40, {'tail': 1}]


def test_json_rejects_excess_depth_and_invalid_unicode_after_cooperative_boundaries():
    nested = ' ' * (65536 + 5) + '[' * 33 + '0' + ']' * 33
    with pytest.raises(ValueError, match='nesting'):
        storage._strict_json(nested.encode('utf-8'))
    # The iterative LIFO walk reaches the invalid first element after >1024
    # later elements, so a scheduling checkpoint must not truncate validation.
    data = json.dumps(['\ud800'] + ['safe'] * 2048).encode('ascii')
    with pytest.raises(ValueError, match='Unicode'):
        storage._strict_json(data)


def test_streamed_canonical_bytes_match_v1_encoder_across_utf8_and_chunk_boundaries():
    from foundry_monitor.replay_codec import CHUNK_BYTES, canonical_chunks
    value = {'z': [None, True, False, 0, -0.0, 1e-15, 2**63 - 1],
             'a': ['quote"\\\n\t\u0000', '\u00e9\U0001f6e0' * 20_000, {'escaped': '\\"'}]}
    chunks = list(canonical_chunks(value))
    assert len(chunks) > 1
    assert all(0 < len(chunk) <= CHUNK_BYTES for chunk in chunks)
    assert b''.join(chunks) == storage._canonical(value)


@pytest.mark.parametrize('exporter,kind', [(storage.save_incident, storage.INCIDENT_FORMAT),
                                          (storage.export_report, storage.REPORT_FORMAT)])
def test_streamed_document_is_byte_identical_to_existing_v1(tmp_path, payload, exporter, kind):
    body = {'format': kind, 'payload': payload, 'report': storage.diagnostic_report(payload)}
    checksum = hashlib.sha256(storage._canonical(body)).hexdigest()
    expected = storage._canonical(dict(body, sha256=checksum)) + b'\n'
    path = tmp_path / 'canonical-v1.json'
    exporter(path, payload)
    assert path.read_bytes() == expected


def test_existing_v1_key_order_whitespace_and_escapes_are_accepted(tmp_path, payload):
    path = tmp_path / 'ordinary-v1.json'
    storage.save_incident(path, payload)
    document = json.loads(path.read_bytes())

    def reversed_objects(value):
        if isinstance(value, dict):
            return {key: reversed_objects(item) for key, item in reversed(list(value.items()))}
        if isinstance(value, list):
            return [reversed_objects(item) for item in value]
        return value

    text = json.dumps(reversed_objects(document), ensure_ascii=True, indent=3)
    text = text.replace('"frames"', '"fr\\u0061mes"').replace('fixture.exe', 'fixtur\\u0065.exe')
    path.write_text('\r\n  ' + text + '\t\r\n', encoding='utf-8')
    assert storage.load_incident(path) == payload


def test_aggregate_nodes_use_schema_bounds_without_raising_generic_fragment_limit(tmp_path, monkeypatch):
    buffer = ReplayBuffer()
    rows = [{'pid': index + 10, 'created': 100.0 + index, 'name': 'SYNTHETIC.exe'} for index in range(40)]
    for timestamp in range(1, 6):
        buffer.add_process({'sampled_at': float(timestamp), 'rows': rows, 'logical_cpus': 4})
    incident = buffer.incident()
    # Scaled boundary regression: the aggregate exceeds the unchanged strict
    # parser's test ceiling; each legitimate schema fragment remains below it.
    monkeypatch.setattr(storage, 'MAX_JSON_NODES', 2000)
    with pytest.raises(ValueError, match='item limit'):
        storage._strict_json(storage._canonical(incident))
    path = tmp_path / 'bounded-fragments.json'
    storage.save_incident(path, incident)
    assert storage.load_incident(path) == incident
    assert storage.MAX_JSON_NODES == 2000


@pytest.mark.parametrize('mutation', [
    lambda text: text + ' null',
    lambda text: text[:-4],
    lambda text: text.replace('"pid":42', '"pid":42,"p\\u0069d":42', 1),
    lambda text: text.replace('"pid":42', '"unknown":1,"pid":42', 1),
    lambda text: text.replace('"pid":42', '"pid":[42]', 1),
    lambda text: text.replace('"pid":42', '"pid":true', 1),
    lambda text: text.replace('"name":"fixture.exe"', '"name":"' + 'x' * 2049 + '"', 1),
])
def test_streamed_reader_refuses_ambiguous_or_unbounded_structure(tmp_path, payload, mutation):
    path = tmp_path / 'malformed-v1.json'
    storage.save_incident(path, payload)
    original = path.read_text(encoding='utf-8')
    modified = mutation(original)
    assert modified != original
    path.write_text(modified, encoding='utf-8')
    with pytest.raises(ValueError):
        storage.load_incident(path)


def test_streamed_reader_enforces_frame_and_row_cardinality_before_return(tmp_path, payload, monkeypatch):
    from foundry_monitor import replay_codec
    path = tmp_path / 'bounded-v1.json'
    storage.save_incident(path, payload)
    monkeypatch.setattr(replay_codec, 'MAX_FRAMES', 1)
    with pytest.raises(ValueError, match='cardinality'):
        storage.load_incident(path)
    monkeypatch.setattr(replay_codec, 'MAX_FRAMES', 3600)
    monkeypatch.setattr(replay_codec, 'MAX_PROCESSES', 0)
    with pytest.raises(ValueError, match='cardinality'):
        storage.load_incident(path)


def test_cancellation_before_publication_cleans_owned_staging(tmp_path, payload, monkeypatch):
    import threading
    cancel = threading.Event()
    original = storage.os.fsync

    def cancel_after_flush(descriptor):
        original(descriptor)
        cancel.set()

    monkeypatch.setattr(storage.os, 'fsync', cancel_after_flush)
    with pytest.raises(InterruptedError, match='cancelled'):
        storage.save_incident(tmp_path / 'cancelled.json', payload, cancel=cancel)
    assert not list(tmp_path.iterdir())


def test_cancelled_read_never_returns_a_partial_payload(tmp_path, payload):
    import threading
    path = tmp_path / 'kept.json'
    storage.save_incident(path, payload)
    original = path.read_bytes()
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(InterruptedError, match='cancelled'):
        storage.load_incident(path, cancel=cancel)
    assert path.read_bytes() == original


def test_fragment_budget_does_not_reject_arbitrary_formatting_or_join_invalid_tokens():
    from io import BytesIO
    reader = storage._reader(BytesIO(b'{"k":' + b' \t\r\n' * 1000 + b'1}'))
    assert reader.fragment(limit=32) == {'k': 1}
    reader.finish()
    reader = storage._reader(BytesIO(b'{"k":1' + b' \t\r\n' * 1000 + b'2}'))
    with pytest.raises(ValueError):
        reader.fragment(limit=32)


def test_streamed_document_freezes_caller_owned_data_before_file_io(payload):
    original = copy.deepcopy(payload)
    chunks, _checksum = storage._document(payload, storage.INCIDENT_FORMAT)
    payload['frames'].clear()
    document = json.loads(b''.join(chunks))
    assert document['payload'] == original


@pytest.mark.parametrize('bad_row', [{}, {'pid': 42}])
def test_incomplete_row_is_rejected_before_another_row_is_decoded(bad_row):
    from io import BytesIO
    decoded = []
    data = b'[' + storage._canonical(bad_row) + b',' + b'{},' * 10_000 + b'{}]'
    reader = storage._reader(BytesIO(data))
    original = reader.decode

    def count(fragment):
        value = original(fragment)
        decoded.append(value)
        return value

    reader.decode = count
    with pytest.raises(ValueError, match='process fields'):
        reader.rows()
    assert decoded == [bad_row]
    assert reader.position == 1 + len(storage._canonical(bad_row))


def test_invalid_quality_and_duplicate_pid_are_rejected_before_append(payload):
    from io import BytesIO
    row = copy.deepcopy(payload['frames'][1]['data']['rows'][0])
    row['rate_quality'] = {}
    reader = storage._reader(BytesIO(storage._canonical([row, {}])))
    with pytest.raises(ValueError, match='quality'):
        reader.rows()
    row = payload['frames'][1]['data']['rows'][0]
    reader = storage._reader(BytesIO(storage._canonical([row, row, {}])))
    with pytest.raises(ValueError, match='duplicate PID'):
        reader.rows()


@pytest.mark.parametrize('object_kind', ['document', 'payload', 'frame'])
def test_fixed_container_required_fields_are_checked_on_completion(object_kind):
    from io import BytesIO
    reader = storage._reader(BytesIO(b'{}'))
    with pytest.raises(ValueError, match='required'):
        getattr(reader, object_kind)()


def test_frame_data_shape_is_checked_before_next_frame(payload):
    from io import BytesIO
    frame = copy.deepcopy(payload['frames'][1])
    frame['data'] = {'reason': 'paused'}
    encoded = storage._canonical(frame)
    reader = storage._reader(BytesIO(encoded + b' UNREAD NEXT FRAME'))
    with pytest.raises(ValueError, match='data fields'):
        reader.frame()
    assert reader.position == len(encoded)


def test_row_fragment_size_and_depth_are_checked_before_generic_decode(monkeypatch):
    from io import BytesIO
    from foundry_monitor.replay_codec import ROW_BYTES
    for data in (b'{"name":"' + b'x' * ROW_BYTES + b'"}',
                 b'{"name":' + b'[' * 33 + b'0' + b']' * 33 + b'}'):
        reader = storage._reader(BytesIO(data))
        def forbidden(_data):
            pytest.fail('Unbounded row reached the allocating JSON decoder.')
        reader.decode = forbidden
        with pytest.raises(ValueError, match='fragment limit|nesting limit'):
            reader.row()


def test_report_analysis_observes_cancel_token(payload, monkeypatch):
    import threading
    cancel = threading.Event()
    original = storage.validate_incident

    def cancel_after_validation(value, *, cancel=None):
        result = original(value, cancel=cancel)
        cancel.set()
        return result

    monkeypatch.setattr(storage, 'validate_incident', cancel_after_validation)
    with pytest.raises(InterruptedError, match='cancelled'):
        storage.diagnostic_report(payload, cancel=cancel)


def test_row_scanner_preserves_escape_state_across_input_buffers(payload):
    from io import BytesIO
    from foundry_monitor.replay_codec import CHUNK_BYTES
    row = copy.deepcopy(payload['frames'][1]['data']['rows'][0])
    row['name'] = 'a"b.exe'
    encoded = storage._canonical(row)
    escape = encoded.index(b'\\"')
    reader = storage._reader(BytesIO(b' ' * (CHUNK_BYTES - 1 - escape) + encoded))
    assert reader.row() == row
    reader.finish()


def test_bounded_row_encoder_keeps_native_created_and_unknown_identity_bytes(tmp_path):
    from foundry_monitor.replay_codec import canonical_chunks
    buffer = ReplayBuffer()
    buffer.add_process({'sampled_at': 1., 'logical_cpus': 4, 'rows': [
        {'pid': 1, 'name': 'native.exe', 'native_created': 123456789123456789},
        {'pid': 2, 'name': '\u00e9\U0001f6e0.exe', 'created': 1.234567891234567},
        {'pid': 3, 'name': 'unknown.exe', 'cpu_percent': -0.0},
    ]})
    incident = buffer.incident()
    assert b''.join(canonical_chunks(incident)) == storage._canonical(incident)
    path = tmp_path / 'identity-variants.json'
    storage.save_incident(path, incident)
    assert storage.load_incident(path) == incident
