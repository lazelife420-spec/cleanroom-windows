import ctypes as ct
import os
import socket
import threading
import time
from types import SimpleNamespace

import pytest

from foundry_monitor import windows_io as native


def interface_row(name='Ethernet fixture', index=7):
    row = native.InterfaceRow()
    for offset, value in enumerate(name.encode('utf-16-le')):
        ct.c_ubyte.from_address(ct.addressof(row) + native.InterfaceRow.Alias.offset + offset).value = value
    row.InterfaceIndex = index
    row.Mtu, row.OperStatus, row.TransmitLinkSpeed = 1500, 1, 2_500_000_000
    row.InOctets, row.OutOctets = 500, 600
    row.InUcastPkts, row.InNUcastPkts, row.OutUcastPkts, row.OutNUcastPkts = 2, 3, 4, 5
    row.InErrors, row.OutErrors, row.InDiscards, row.OutDiscards = 6, 7, 8, 9
    return row


def interface_api(rows):
    buffer = ct.create_string_buffer(native.InterfaceTable.Table.offset + len(rows) * ct.sizeof(native.InterfaceRow))
    native.U32.from_buffer(buffer).value = len(rows)
    for index, row in enumerate(rows):
        ct.memmove(ct.addressof(buffer) + native.InterfaceTable.Table.offset + index * ct.sizeof(row), ct.byref(row), ct.sizeof(row))
    calls = {'get': 0, 'free': 0}

    def get(pointer):
        calls['get'] += 1
        pointer._obj.value = ct.addressof(buffer)
        return 0

    def free(pointer):
        assert pointer.value == ct.addressof(buffer)
        calls['free'] += 1

    def query(address, output, length):
        assert length == ct.sizeof(native.MemoryInformation)
        row = output._obj
        row.BaseAddress, row.RegionSize = ct.addressof(buffer), ct.sizeof(buffer)
        row.State, row.Protect = 0x1000, 4
        return length

    def addresses(family, flags, reserved, output, size):
        for index, source in enumerate(rows):
            row = native.AdapterPrefix.from_buffer(output, index * ct.sizeof(native.AdapterPrefix))
            row.Length, row.IfIndex = ct.sizeof(row), source.InterfaceIndex
            row.Next = ct.addressof(output) + (index + 1) * ct.sizeof(row) if index < len(rows) - 1 else None
        size._obj.value = len(rows) * ct.sizeof(native.AdapterPrefix)
        return 0 if rows else 232

    return (SimpleNamespace(GetIfTable2=get, FreeMibTable=free, GetAdaptersAddresses=addresses),
            SimpleNamespace(VirtualQuery=query)), calls, buffer


def address_buffer(interface_index=7):
    buffer = ct.create_string_buffer(1024)
    base = ct.addressof(buffer)
    row = native.AdapterPrefix.from_buffer(buffer)
    row.Length, row.IfIndex = ct.sizeof(row), interface_index
    row.FirstUnicastAddress = base + 256
    for offset, address, family in ((256, '192.0.2.9', 2), (384, '2001:db8::2', 23)):
        unicast = native.UnicastPrefix.from_address(base + offset)
        unicast.Length = ct.sizeof(unicast)
        unicast.Address.pointer = base + offset + 64
        unicast.Address.length = 16 if family == 2 else 28
        raw = bytearray(unicast.Address.length)
        raw[:2] = family.to_bytes(2, 'little')
        packed = socket.inet_pton(socket.AF_INET if family == 2 else socket.AF_INET6, address)
        raw[4 if family == 2 else 8:8 if family == 2 else 24] = packed
        ct.memmove(unicast.Address.pointer, bytes(raw), len(raw))
        unicast.Next = base + 384 if offset == 256 else None
    return buffer


def test_windows_abi_sizes_and_offsets_are_exact_for_x64():
    if ct.sizeof(ct.c_void_p) != 8:
        pytest.skip('x64 package ABI')
    assert ct.sizeof(native.InterfaceRow) == 1352
    assert native.InterfaceTable.Table.offset == 8
    assert native.InterfaceRow.TransmitLinkSpeed.offset == 1192
    assert ct.sizeof(native.AdapterPrefix) == 112
    assert native.AdapterPrefix.Ipv6IfIndex.offset == 108
    assert ct.sizeof(native.UnicastPrefix) == 32
    assert ct.sizeof(native.MemoryInformation) == 48
    assert ct.sizeof(native.DiskPerformance) == 88


def test_shared_network_frame_units_totals_and_filter_exclusion():
    second, filtered = interface_row('Wi-Fi fixture', 8), interface_row('Filter fixture', 9)
    filtered.InterfaceAndOperStatusFlags = 2
    api, calls, _ = interface_api([interface_row(), second, filtered])
    provider = native.WindowsIoProvider(api)
    values = provider.net_io_counters(pernic=True)
    assert set(values) == {'Ethernet fixture', 'Wi-Fi fixture'}
    assert values['Ethernet fixture'] == native.NetworkCounters(600, 500, 9, 5, 6, 7, 8, 9)
    assert provider.net_io_counters().bytes_recv == 1000
    assert provider.net_if_stats()['Ethernet fixture'] == native.AdapterStats(True, 2500, 1500)
    assert calls == {'get': 1, 'free': 1}
    provider.reset()
    provider.net_io_counters(pernic=True)
    assert calls == {'get': 2, 'free': 2}


@pytest.mark.parametrize('failure', ['too_many', 'bad_range', 'duplicate_alias', 'bad_mac'])
def test_malformed_native_interface_table_is_rejected_and_freed(failure):
    api, calls, buffer = interface_api([interface_row(), interface_row('Other', 8)])
    if failure == 'too_many':
        native.U32.from_buffer(buffer).value = native.MAX_INTERFACES + 1
    elif failure == 'bad_range':
        native.U32.from_buffer(buffer).value = 4
    elif failure == 'duplicate_alias':
        ct.memmove(ct.addressof(buffer) + native.InterfaceTable.Table.offset + ct.sizeof(native.InterfaceRow),
                   ct.byref(interface_row()), ct.sizeof(native.InterfaceRow))
    else:
        native.InterfaceRow.from_buffer(buffer, native.InterfaceTable.Table.offset).PhysicalAddressLength = 33
    provider = native.WindowsIoProvider(api)
    for operation in (lambda: provider.net_io_counters(pernic=True), provider.net_if_stats):
        with pytest.raises(OSError):
            operation()
    assert calls == {'get': 1, 'free': 1}, 'Failure is cached for the whole frame.'


def test_addresses_join_by_interface_index_and_decode_ipv4_and_ipv6():
    api, _, _ = interface_api([interface_row()])
    rows = native.read_interfaces(api)
    result = native.parse_addresses(address_buffer(), rows)
    assert [item.address for item in result['Ethernet fixture']] == ['192.0.2.9', '2001:db8::2']


def test_ipv6_scope_is_preserved_and_unused_allocation_is_not_a_valid_pointer():
    api, _, _ = interface_api([interface_row()])
    rows, buffer = native.read_interfaces(api), address_buffer()
    base = ct.addressof(buffer)
    ipv6 = native.UnicastPrefix.from_address(base + 384)
    native.U32.from_address(ipv6.Address.pointer + 24).value = 7
    assert native.parse_addresses(buffer, rows)['Ethernet fixture'][-1].address == '2001:db8::2%7'
    ipv6.Address.pointer = base + 700
    with pytest.raises(OSError, match='outside its buffer'):
        native.parse_addresses(buffer, rows, 512)


@pytest.mark.parametrize('failure', ['adapter_cycle', 'outside_adapter', 'short_adapter', 'address_cycle',
                                     'outside_socket', 'short_socket', 'outside_unicast'])
def test_adapter_linked_lists_and_sockets_stay_inside_the_owned_buffer(failure):
    api, _, _ = interface_api([interface_row()])
    rows = native.read_interfaces(api)
    buffer = address_buffer()
    base = ct.addressof(buffer)
    adapter = native.AdapterPrefix.from_buffer(buffer)
    first = native.UnicastPrefix.from_address(base + 256)
    if failure == 'adapter_cycle':
        adapter.Next = base
    elif failure == 'outside_adapter':
        adapter.Next = base + ct.sizeof(buffer)
    elif failure == 'short_adapter':
        adapter.Length = 8
    elif failure == 'address_cycle':
        first.Next = base + 256
    elif failure == 'outside_socket':
        first.Address.pointer = base + ct.sizeof(buffer) - 2
    elif failure == 'short_socket':
        first.Address.length = 8
    else:
        adapter.FirstUnicastAddress = base - 16
    with pytest.raises(OSError):
        native.parse_addresses(buffer, rows)


def test_adapter_growth_retries_are_bounded_and_no_data_is_empty():
    calls = []
    def grow(family, flags, reserved, buffer, size):
        calls.append(size._obj.value)
        size._obj.value *= 2
        return 111
    api = SimpleNamespace(GetAdaptersAddresses=grow), None
    with pytest.raises(OSError, match='kept changing'):
        native.read_addresses({}, api)
    assert calls == [15360, 30720, 61440]
    api[0].GetAdaptersAddresses = lambda *args: 232
    assert native.read_addresses({}, api) == {}
    def oversized(*args):
        args[-1]._obj.value = native.MAX_ADDRESS_BUFFER + 1
        return 111
    api[0].GetAdaptersAddresses = oversized
    with pytest.raises(OSError, match='exceeds'):
        native.read_addresses({}, api)


@pytest.mark.parametrize('initial_state', ['empty', 'error'])
def test_membership_and_addresses_cache_empty_and_failed_queries_for_ten_seconds(initial_state):
    api, _, _ = interface_api([interface_row()])
    original = api[0].GetAdaptersAddresses
    tick, calls = [0], []
    def addresses(*args):
        calls.append(tick[0])
        if tick[0] < 10:
            return 232 if initial_state == 'empty' else 5
        return original(*args)
    api[0].GetAdaptersAddresses = addresses
    provider = native.WindowsIoProvider(api, clock=lambda: tick[0])
    for moment in (0, .5, 1, 9.999):
        tick[0] = moment
        provider.reset()
        if initial_state == 'empty':
            assert provider.net_io_counters(pernic=True) == {}
            assert provider.net_if_addrs() == {}
        else:
            with pytest.raises(OSError, match='membership'):
                provider.net_io_counters(pernic=True)
            with pytest.raises(OSError, match='membership'):
                provider.net_if_addrs()
        assert calls == [0]
    tick[0] = 10
    provider.reset()
    assert set(provider.net_io_counters(pernic=True)) == {'Ethernet fixture'}
    assert set(provider.net_if_stats()) == set(provider.net_if_addrs()) == {'Ethernet fixture'}
    assert calls == [0, 10], 'Stats, membership, and addresses must share one native query.'


def test_membership_changes_preserve_aliases_and_reset_only_aggregate_traffic_baseline():
    from foundry_monitor.counters import SystemCollector
    from tests.test_monitor_performance import NoGpu, Provider
    rows = [interface_row(), interface_row('Wi-Fi fixture', 8)]
    api, _, buffer = interface_api(rows)
    original = api[0].GetAdaptersAddresses
    provider = Provider()
    reads = []
    def addresses(*args):
        reads.append(provider.tick)
        code = original(*args)
        if provider.tick < 10 or provider.tick >= 20:
            native.AdapterPrefix.from_buffer(args[3]).Next = None
        return code
    api[0].GetAdaptersAddresses = addresses
    io = native.WindowsIoProvider(api, lambda: provider.tick)
    provider.net_io_counters = io.net_io_counters
    provider.net_if_stats, provider.net_if_addrs = io.net_if_stats, io.net_if_addrs
    provider.reset = io.reset
    collector = SystemCollector(provider, lambda: provider.tick, NoGpu, lambda: {})
    def sample(tick):
        provider.tick = tick
        for index in range(2):
            row = native.InterfaceRow.from_buffer(buffer, native.InterfaceTable.Table.offset + index * ct.sizeof(native.InterfaceRow))
            row.InOctets = 1000 + tick * 100
        return collector.sample()
    try:
        assert sample(0)['net_recv_bps'] is None
        before = sample(1)
        assert before['net_recv_bps'] == 100
        assert [row['name'] for row in before['adapters']] == ['Ethernet fixture']
        added = sample(10)
        assert added['net_recv_bps'] is None
        assert added['adapters'][0]['recv_bps'] == 100
        assert [row['name'] for row in added['adapters']] == ['Ethernet fixture', 'Wi-Fi fixture']
        assert sample(11)['net_recv_bps'] == 200
        assert sample(20)['net_recv_bps'] is None
        assert sample(21)['net_recv_bps'] == 100
        assert reads == [0, 10, 20]
    finally:
        collector.close()


def disk_api():
    calls = {'open': [], 'close': [], 'io': []}
    def open_file(path, access, share, security, creation, flags, template):
        calls['open'].append(path)
        assert (access, share, security, creation, flags, template) == (0, 3, None, 3, 0, None)
        return 123 if path == r'\\.\PhysicalDrive0' else ct.c_void_p(-1).value
    def read(handle, code, input_buffer, input_size, output, output_size, returned, overlapped):
        assert (handle, code, input_buffer, input_size, overlapped) == (123, 0x70020, None, 0, None)
        calls['io'].append(output_size)
        row = native.DiskPerformance.from_buffer(output)
        row.ReadCount, row.WriteCount, row.BytesRead, row.BytesWritten = 10, 20, 300, 400
        returned._obj.value = ct.sizeof(row)
        return 1
    kernel = SimpleNamespace(CreateFileW=open_file, DeviceIoControl=read, CloseHandle=calls['close'].append)
    return (None, kernel), calls


def test_disk_identifiers_counters_handle_cleanup_and_shared_frame():
    api, calls = disk_api()
    provider = native.WindowsIoProvider(api)
    assert provider.disk_io_counters(perdisk=True) == {'PhysicalDrive0': native.DiskCounters(10, 20, 300, 400)}
    assert provider.disk_io_counters() == native.DiskCounters(10, 20, 300, 400)
    assert len(calls['open']) == 33 and calls['close'] == [123]
    provider.reset()
    provider.disk_io_counters()
    assert calls['close'] == [123, 123]


@pytest.mark.skipif(os.name != 'nt', reason='Windows last-error API')
@pytest.mark.parametrize('failure', ['truncated', 'unsupported', 'resize', 'failed'])
def test_disk_error_and_buffer_growth_close_every_open_handle(failure):
    api, calls = disk_api()
    original = api[1].DeviceIoControl
    def read(*args):
        if failure == 'truncated':
            args[-2]._obj.value = 1
            return 1
        if failure == 'resize' and len(calls['io']) == 2:
            return original(*args)
        calls['io'].append(args[5])
        ct.set_last_error({'unsupported': 50, 'resize': 122, 'failed': 5}[failure])
        return 0
    api[1].DeviceIoControl = read
    if failure in ('truncated', 'failed'):
        with pytest.raises(OSError):
            native.read_disks(api)
    else:
        result = native.read_disks(api)
        assert bool(result) == (failure == 'resize')
    assert calls['close'] == [123]
    if failure == 'resize':
        assert calls['io'] == [88, 176, 352]


@pytest.mark.skipif(os.name != 'nt', reason='Read-only native Windows counters')
def test_native_api_uses_gil_releasing_functions_and_stable_ctypes_types():
    api = native._api()
    for dll, names in ((api[0], ('GetIfTable2', 'FreeMibTable', 'GetAdaptersAddresses')),
                       (api[1], ('VirtualQuery', 'CreateFileW', 'DeviceIoControl', 'CloseHandle'))):
        for name in names:
            assert not getattr(dll, name)._flags_ & ct._FUNCFLAG_PYTHONAPI
    provider = native.WindowsIoProvider()
    first = provider.net_io_counters(pernic=True)
    addresses = provider.net_if_addrs()
    assert first and set(addresses).issubset(first)
    assert provider.disk_io_counters(perdisk=True)
    before = len(ct._pointer_type_cache)
    for _ in range(5):
        provider.reset()
        assert provider.net_io_counters(pernic=True)
        assert provider.net_if_stats()
    assert len(ct._pointer_type_cache) == before


@pytest.mark.skipif(os.name != 'nt', reason='Native WinDLL blocking-call regression')
def test_slow_native_disk_call_does_not_hold_the_python_main_thread():
    api, calls = disk_api()
    sleep = ct.WinDLL('kernel32.dll', winmode=0x800).Sleep
    sleep.argtypes, sleep.restype = [native.U32], None
    entered, finished = threading.Event(), threading.Event()
    original = api[1].DeviceIoControl
    errors = []
    def slow_read(*args):
        entered.set()
        sleep(250)
        return original(*args)
    api[1].DeviceIoControl = slow_read
    def worker():
        try:
            native.read_disks(api)
        except Exception as error:
            errors.append(error)
        finally:
            finished.set()
    thread = threading.Thread(target=worker)
    thread.start()
    assert entered.wait(2)
    beats = []
    while not finished.wait(.01):
        beats.append(time.monotonic())
    thread.join(2)
    assert not thread.is_alive() and not errors and calls['close'] == [123]
    assert len(beats) >= 10, 'The Python main thread must remain runnable during the native wait.'
