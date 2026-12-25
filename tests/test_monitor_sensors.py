import ctypes
from types import SimpleNamespace

from foundry_monitor.sensors import NvmlSensors, SensorCollector, _nvml_types
from foundry_monitor.preferences import normalize_icon, normalize_preferences
from foundry_monitor.tray import MonitorPreferencesDialog, icon_history, target_choices, project_icon_sample
from foundry_monitor.performance import PerformancePage
from tests.test_monitor_tray import app as app_fixture, tray as tray_fixture, sample, dispose

app, tray = app_fixture, tray_fixture


class Function:
    def __init__(self, operation): self.operation = operation
    def __call__(self, *args): return self.operation(*args)


def fake_nvml():
    def unsigned(pointer, value):
        pointer._obj.value = value
        return 0
    def memory(handle, pointer):
        pointer._obj.total, pointer._obj.used, pointer._obj.free = 1000, 400, 600
        return 0
    def name(handle, buffer, size):
        buffer.value = b'Test GPU'
        return 0
    def utilization(handle, pointer):
        pointer._obj.gpu = 35
        return 0
    def identifier(handle, buffer, size):
        buffer.value = b'GPU-test-stable-id'
        return 0
    return SimpleNamespace(**{key: Function(value) for key, value in {
        'nvmlInit_v2': lambda: 0, 'nvmlShutdown': lambda: 0,
        'nvmlDeviceGetCount_v2': lambda out: unsigned(out, 1),
        'nvmlDeviceGetHandleByIndex_v2': lambda index, out: unsigned(out, 42),
        'nvmlDeviceGetName': name, 'nvmlDeviceGetMemoryInfo': memory,
        'nvmlDeviceGetUUID': identifier,
        'nvmlDeviceGetTemperature': lambda handle, sensor, out: unsigned(out, 62),
        'nvmlDeviceGetPowerUsage': lambda handle, out: unsigned(out, 75400),
        'nvmlDeviceGetFanSpeed': lambda handle, out: 3,
        'nvmlDeviceGetUtilizationRates': utilization}.items()})


def test_optional_nvml_values_preserve_units_and_unsupported_fields():
    sensor = NvmlSensors(fake_nvml)
    try:
        row = sensor.sample()[0]
        assert row['temperature_c'] == 62 and row['power_w'] == 75.4
        assert row['memory_percent'] == 40 and row['memory_used'] == 400
        assert row['id'] == 'nvml:GPU-test-stable-id'
        assert row['fan_percent'] is None and row['gpu_percent'] == 35
        before = len(ctypes._pointer_type_cache)
        for _ in range(100):
            assert sensor.sample()[0]['name'] == 'Test GPU'
        assert len(ctypes._pointer_type_cache) == before
        assert _nvml_types() is _nvml_types()
    finally:
        sensor.close()
    assert sensor.sample() == []


def test_missing_and_unsupported_gpu_memory_do_not_become_zero():
    def fail(): raise OSError('Not installed')
    sensor = NvmlSensors(fail)
    assert sensor.sample() == [] and sensor.error
    dll = fake_nvml()
    dll.nvmlDeviceGetMemoryInfo = Function(lambda *args: 3)
    sensor = NvmlSensors(lambda: dll)
    try:
        assert sensor.sample()[0]['memory_percent'] is None
    finally:
        sensor.close()


def test_gpu_identity_is_independent_of_enumeration_index_and_unavailable_is_not_invented():
    sensor = NvmlSensors(fake_nvml)
    try:
        before = sensor.sample()[0]['id']
        _, handle = sensor.devices[0]
        sensor.devices = [(9, handle)]
        assert sensor.sample()[0]['id'] == before
    finally:
        sensor.close()
    dll = fake_nvml()
    dll.nvmlDeviceGetUUID = Function(lambda *args: 3)
    sensor = NvmlSensors(lambda: dll)
    try:
        row = sensor.sample()[0]
        assert row['id'] == '' and row['memory_percent'] == 40
    finally:
        sensor.close()


def test_windows_gpu_adapter_memory_is_not_percent_without_capacity():
    class Counter:
        def __init__(self, path): self.path = path
        def raw_sample(self): return [('luid_test_phys_0', 1024), ('bad', float('nan'))], ''
        def close(self): pass
    collector = SensorCollector(lambda: NvmlSensors(fake_nvml), Counter)
    try:
        snapshot = collector.sample()
        assert snapshot['gpu_memory'] == [{'id': 'luid_test_phys_0', 'dedicated_used': 1024, 'shared_used': 1024}]
        assert snapshot['sensor_devices'][0]['memory_percent'] == 40
    finally:
        collector.close()


def test_selected_tray_channels_render_correct_device_and_gap_when_missing():
    row = dict(sample(100), cpu_cores=[3, 81], disk_history={'Disk0': {'read_bps': 19, 'write_bps': 23}},
        network_history={'Wi-Fi': {'recv_bps': 29, 'sent_bps': 31}},
        gpu_history={'gpu1': {'percent': 67}}, sensor_history={'nvml:0': {'memory_percent': 42}})
    for mode, target, field, expected in [('cpu', '1', 'cpu_percent', 81),
            ('disk', 'Disk0', 'disk_read_bps', 19), ('network', 'Wi-Fi', 'net_recv_bps', 29),
            ('gpu', 'gpu1', 'cpu_percent', 67), ('gpu_memory', 'nvml:0', 'cpu_percent', 42)]:
        settings = normalize_icon({'mode': mode, 'target': target})
        _, history = icon_history(settings, [row], 120)
        assert history[-1][field] == expected
        _, missing = icon_history(settings, [sample(100)], 120)
        assert missing[-1][field] is None


def test_gpu_without_stable_identity_can_feed_aggregate_but_never_an_individual_target(tray):
    controller, _ = tray
    controller._sample(dict(sample(), sensor_devices=[{'id': '', 'memory_percent': 43}]))
    row = controller.history[-1]
    assert row['sensor_history'] == {} and target_choices('gpu_memory', row) == []
    assert project_icon_sample(normalize_icon({'mode': 'gpu_memory'}), row)['cpu_percent'] == 43
    assert project_icon_sample(normalize_icon({'mode': 'gpu_memory', 'target': 'nvml:0'}), row)['cpu_percent'] is None


def test_device_picker_persists_missing_targets_and_lists_live_sources(app):
    dialog = MonitorPreferencesDialog(normalize_preferences({'icons': [{'mode': 'cpu', 'target': '12'}]}),
        [dict(sample(), cpu_cores=[10, 20])])
    try:
        assert dialog.target.currentData() == '12' and 'unavailable' in dialog.target.currentText()
        assert dialog.target.findData('1') >= 0
        dialog.target.setCurrentIndex(dialog.target.findData('1'))
        assert dialog.values()['icons'][0]['target'] == '1'
        dialog.mode.setCurrentIndex(dialog.mode.findData('network'))
        assert dialog.values()['icons'][0]['target'] == ''
    finally:
        dispose(dialog)


def test_real_sensor_panel_and_selected_tray_tooltip_use_shared_samples(tray, app):
    controller, _ = tray
    page = PerformancePage(controller)
    page.show()
    page.tabs.setCurrentIndex(5)
    sensor = NvmlSensors(fake_nvml)
    try:
        controller.apply_settings({'icons': [{'mode': 'gpu_memory', 'target': 'nvml:GPU-test-stable-id'}, {'mode': 'cpu', 'target': '1'}]})
        controller._sample(dict(sample(), cpu_cores=[3, 81], sensor_devices=sensor.sample(),
            gpu_memory=[{'id': 'gpu', 'dedicated_used': 1024, 'shared_used': None}], npu_error='NPU unavailable'))
        app.processEvents()
        assert page.sensors.item(0, 1).text() == '62.0 °C'
        assert page.gpu_memory.item(0, 2).text() == 'Unavailable'
        assert 'NPU unavailable' in page.sensor_note.text()
        assert '40.0%' in controller.icons[0].tooltip
        assert '81.0%' in controller.icons[1].tooltip
        assert 'name' not in controller.history[-1]['sensor_history']['nvml:GPU-test-stable-id']
    finally:
        sensor.close()
        page.close()
        dispose(page)
