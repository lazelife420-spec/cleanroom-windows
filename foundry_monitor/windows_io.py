"""Windows I/O counters whose operating-system calls release Python's GIL.

GetIfTable2 supplies one shared frame of interface counters and link metadata.
GetAdaptersAddresses refreshes IP-bound membership and addresses every ten seconds.
All native pointers are copied while their owning allocation remains alive.

ABI references:
https://learn.microsoft.com/windows/win32/api/netioapi/ns-netioapi-mib_if_row2
https://learn.microsoft.com/windows/win32/api/netioapi/nf-netioapi-getiftable2
https://learn.microsoft.com/windows/win32/api/iptypes/ns-iptypes-ip_adapter_addresses_lh
https://learn.microsoft.com/windows/win32/api/iptypes/ns-iptypes-ip_adapter_unicast_address_lh
https://learn.microsoft.com/windows/win32/api/winioctl/ni-winioctl-ioctl_disk_performance
"""
from __future__ import annotations

from collections import namedtuple
import ctypes as ct
from dataclasses import dataclass
from functools import lru_cache
import os
import socket
import time


U8, U16, U32, U64 = ct.c_uint8, ct.c_uint16, ct.c_uint32, ct.c_uint64
MAX_INTERFACES = 4096
MAX_ADDRESS_BUFFER = 4 * 1024 * 1024
NetworkCounters = namedtuple('NetworkCounters', 'bytes_sent bytes_recv packets_sent packets_recv errin errout dropin dropout')
AdapterStats = namedtuple('AdapterStats', 'isup speed mtu')
AdapterAddress = namedtuple('AdapterAddress', 'address')
DiskCounters = namedtuple('DiskCounters', 'read_count write_count read_bytes write_bytes')


class Guid(ct.Structure):
    _fields_ = [('Data1', U32), ('Data2', U16), ('Data3', U16), ('Data4', U8 * 8)]


class InterfaceRow(ct.Structure):
    _fields_ = [('InterfaceLuid', U64), ('InterfaceIndex', U32), ('InterfaceGuid', Guid),
        ('Alias', U16 * 257), ('Description', U16 * 257), ('PhysicalAddressLength', U32),
        ('PhysicalAddress', U8 * 32), ('PermanentPhysicalAddress', U8 * 32),
        *[(name, U32) for name in ('Mtu', 'Type', 'TunnelType', 'MediaType', 'PhysicalMediumType',
                                 'AccessType', 'DirectionType')],
        ('InterfaceAndOperStatusFlags', U8), ('OperStatus', U32), ('AdminStatus', U32),
        ('MediaConnectState', U32), ('NetworkGuid', Guid), ('ConnectionType', U32),
        *[(name, U64) for name in ('TransmitLinkSpeed', 'ReceiveLinkSpeed', 'InOctets', 'InUcastPkts',
            'InNUcastPkts', 'InDiscards', 'InErrors', 'InUnknownProtos', 'InUcastOctets',
            'InMulticastOctets', 'InBroadcastOctets', 'OutOctets', 'OutUcastPkts',
            'OutNUcastPkts', 'OutDiscards', 'OutErrors', 'OutUcastOctets',
            'OutMulticastOctets', 'OutBroadcastOctets', 'OutQLen')]]


class InterfaceTable(ct.Structure):
    _fields_ = [('NumEntries', U32), ('Table', InterfaceRow * 1)]


class SocketAddress(ct.Structure):
    _fields_ = [('pointer', ct.c_void_p), ('length', ct.c_int32)]


class UnicastPrefix(ct.Structure):
    # Only the version-independent prefix is dereferenced; Length is validated.
    _fields_ = [('Length', U32), ('Flags', U32), ('Next', ct.c_void_p), ('Address', SocketAddress)]


class AdapterPrefix(ct.Structure):
    _fields_ = [('Length', U32), ('IfIndex', U32), ('Next', ct.c_void_p),
        ('AdapterName', ct.c_void_p), ('FirstUnicastAddress', ct.c_void_p),
        ('FirstAnycastAddress', ct.c_void_p), ('FirstMulticastAddress', ct.c_void_p),
        ('FirstDnsServerAddress', ct.c_void_p), ('DnsSuffix', ct.c_void_p),
        ('Description', ct.c_void_p), ('FriendlyName', ct.c_void_p),
        ('PhysicalAddress', U8 * 8), ('PhysicalAddressLength', U32), ('Flags', U32),
        ('Mtu', U32), ('IfType', U32), ('OperStatus', U32), ('Ipv6IfIndex', U32)]


class MemoryInformation(ct.Structure):
    _fields_ = [('BaseAddress', ct.c_void_p), ('AllocationBase', ct.c_void_p),
        ('AllocationProtect', U32), ('RegionSize', ct.c_size_t), ('State', U32),
        ('Protect', U32), ('Type', U32)]


class DiskPerformance(ct.Structure):
    _fields_ = [(name, ct.c_int64) for name in ('BytesRead', 'BytesWritten', 'ReadTime', 'WriteTime', 'IdleTime')] + [
        (name, U32) for name in ('ReadCount', 'WriteCount', 'QueueDepth', 'SplitCount')] + [
        ('QueryTime', ct.c_int64), ('StorageDeviceNumber', U32), ('StorageManagerName', U16 * 8)]


@dataclass(frozen=True)
class InterfaceSample:
    name: str
    index: int
    counters: NetworkCounters
    stats: AdapterStats
    hardware_address: str


@lru_cache(maxsize=1)
def _api():
    if os.name != 'nt':
        raise OSError('Windows I/O counters require Windows.')
    # WinDLL (not PyDLL) releases the GIL around each potentially slow driver call.
    ip = ct.WinDLL('iphlpapi.dll', use_last_error=True, winmode=0x800)
    kernel = ct.WinDLL('kernel32.dll', use_last_error=True, winmode=0x800)
    ip.GetIfTable2.argtypes, ip.GetIfTable2.restype = [ct.POINTER(ct.c_void_p)], U32
    ip.FreeMibTable.argtypes, ip.FreeMibTable.restype = [ct.c_void_p], None
    ip.GetAdaptersAddresses.argtypes = [U32, U32, ct.c_void_p, ct.c_void_p, ct.POINTER(U32)]
    ip.GetAdaptersAddresses.restype = U32
    kernel.VirtualQuery.argtypes = [ct.c_void_p, ct.POINTER(MemoryInformation), ct.c_size_t]
    kernel.VirtualQuery.restype = ct.c_size_t
    kernel.CreateFileW.argtypes = [ct.c_wchar_p, U32, U32, ct.c_void_p, U32, U32, ct.c_void_p]
    kernel.CreateFileW.restype = ct.c_void_p
    kernel.DeviceIoControl.argtypes = [ct.c_void_p, U32, ct.c_void_p, U32, ct.c_void_p, U32, ct.POINTER(U32), ct.c_void_p]
    kernel.DeviceIoControl.restype = ct.c_int
    kernel.CloseHandle.argtypes, kernel.CloseHandle.restype = [ct.c_void_p], ct.c_int
    return ip, kernel


def _readable(kernel, address, size):
    """Check committed readable pages before dereferencing the OS-owned table."""
    if not address or size < 0 or size > MAX_INTERFACES * ct.sizeof(InterfaceRow) + 8:
        raise OSError('Invalid network table range.')
    end = address + size
    if end > (1 << (ct.sizeof(ct.c_void_p) * 8)):
        raise OSError('Network table address overflow.')
    for _ in range(32):
        if address >= end:
            return
        region = MemoryInformation()
        if kernel.VirtualQuery(address, ct.byref(region), ct.sizeof(region)) != ct.sizeof(region):
            break
        region_end = (region.BaseAddress or 0) + region.RegionSize
        if (region.State != 0x1000 or region.Protect & 0x100 or
                (region.Protect & 0xff) not in (2, 4, 8, 0x20, 0x40, 0x80) or
                not (region.BaseAddress or 0) <= address < region_end):
            break
        address = min(end, region_end)
    raise OSError('Network table is not readable.')


def read_interfaces(api=None):
    ip, kernel = api if api is not None else _api()
    pointer = ct.c_void_p()
    code = ip.GetIfTable2(ct.byref(pointer))
    try:
        if code or not pointer.value:
            raise OSError(f'GetIfTable2 failed ({code}).')
        _readable(kernel, pointer.value, ct.sizeof(U32))
        count = U32.from_address(pointer.value).value
        if count > MAX_INTERFACES:
            raise OSError('Network table exceeds the supported interface limit.')
        offset = InterfaceTable.Table.offset
        _readable(kernel, pointer.value, offset + count * ct.sizeof(InterfaceRow))
        samples = {}
        for index in range(count):
            row = InterfaceRow.from_address(pointer.value + offset + index * ct.sizeof(InterfaceRow))
            # Filter modules repeat traffic already represented by their real interface.
            if row.InterfaceAndOperStatusFlags & 2:
                continue
            name = bytes(row.Alias).decode('utf-16-le').split('\0', 1)[0]
            if not name or name in samples:
                raise OSError('Network interface aliases are missing or ambiguous.')
            if row.PhysicalAddressLength > len(row.PhysicalAddress):
                raise OSError('Invalid network hardware-address length.')
            hardware = '-'.join(f'{part:02X}' for part in row.PhysicalAddress[:row.PhysicalAddressLength])
            samples[name] = InterfaceSample(name, row.InterfaceIndex,
                NetworkCounters(row.OutOctets, row.InOctets, row.OutUcastPkts + row.OutNUcastPkts,
                    row.InUcastPkts + row.InNUcastPkts, row.InErrors, row.OutErrors, row.InDiscards, row.OutDiscards),
                AdapterStats(row.OperStatus == 1, row.TransmitLinkSpeed // 1_000_000, row.Mtu), hardware)
        return samples
    finally:
        if pointer.value:
            ip.FreeMibTable(pointer)


def _owned_prefix(buffer, pointer, structure, used_size):
    base, end = ct.addressof(buffer), ct.addressof(buffer) + used_size
    if (not pointer or pointer % ct.alignment(structure) or
            not base <= pointer <= end - ct.sizeof(structure)):
        raise OSError('Adapter metadata pointer is outside its buffer.')
    value = structure.from_address(pointer)
    if value.Length < ct.sizeof(structure) or value.Length > end - pointer:
        raise OSError('Adapter metadata has an invalid structure length.')
    return value


def _socket_text(buffer, address, used_size):
    base, end = ct.addressof(buffer), ct.addressof(buffer) + used_size
    pointer, size = address.pointer, address.length
    if not pointer or not 2 <= size <= 128 or not base <= pointer <= end - size:
        raise OSError('Adapter socket address is outside its buffer.')
    raw = ct.string_at(pointer, size)
    family = int.from_bytes(raw[:2], 'little')
    if family == 2 and size >= 16:
        return socket.inet_ntop(socket.AF_INET, raw[4:8])
    if family == 23 and size >= 28:
        text = socket.inet_ntop(socket.AF_INET6, raw[8:24])
        scope = int.from_bytes(raw[24:28], 'little')
        return f'{text}%{scope}' if scope else text
    if family in (2, 23):
        raise OSError('Adapter socket address is truncated.')
    return None


def parse_addresses(buffer, interfaces, used_size=None):
    used_size = ct.sizeof(buffer) if used_size is None else used_size
    if not ct.sizeof(AdapterPrefix) <= used_size <= ct.sizeof(buffer):
        raise OSError('Adapter address result has an invalid size.')
    by_index = {row.index: row.name for row in interfaces.values()}
    result = {}
    current, visited = ct.addressof(buffer), set()
    while current:
        if current in visited or len(visited) >= MAX_INTERFACES:
            raise OSError('Adapter metadata contains an invalid linked list.')
        visited.add(current)
        row = _owned_prefix(buffer, current, AdapterPrefix, used_size)
        name = by_index.get(row.IfIndex) or by_index.get(row.Ipv6IfIndex)
        if name:
            if name in result:
                raise OSError('Adapter metadata contains an ambiguous interface.')
            hardware = interfaces[name].hardware_address
            result[name] = [AdapterAddress(hardware)] if hardware else []
            address, seen_addresses = row.FirstUnicastAddress, set()
            while address and len(result[name]) < 32:
                if address in seen_addresses:
                    raise OSError('Adapter addresses contain a cycle.')
                seen_addresses.add(address)
                unicast = _owned_prefix(buffer, address, UnicastPrefix, used_size)
                text = _socket_text(buffer, unicast.Address, used_size)
                if text:
                    result[name].append(AdapterAddress(text))
                if len(seen_addresses) >= 256:
                    raise OSError('Adapter address list exceeds its limit.')
                address = unicast.Next
        current = row.Next
    return result


def read_addresses(interfaces, api=None):
    ip, _ = api if api is not None else _api()
    size = 15 * 1024  # Microsoft's recommended initial allocation avoids a sizing call.
    for _ in range(3):
        buffer = ct.create_string_buffer(size)
        required = U32(size)
        # Skip anycast, multicast, DNS-server and friendly-name payloads; aliases
        # come from the same GetIfTable2 frame as all the displayed counters.
        code = ip.GetAdaptersAddresses(0, 0x2 | 0x4 | 0x8 | 0x20, None, buffer, ct.byref(required))
        if code == 111:  # ERROR_BUFFER_OVERFLOW: interfaces can appear between calls.
            if not size < required.value <= MAX_ADDRESS_BUFFER:
                raise OSError('Adapter address buffer exceeds its limit.')
            size = required.value
            continue
        if code == 232:  # ERROR_NO_DATA is an actual empty inventory, not zero traffic.
            return {}
        if code:
            raise OSError(f'GetAdaptersAddresses failed ({code}).')
        if not ct.sizeof(AdapterPrefix) <= required.value <= size:
            raise OSError('Adapter address result has an invalid size.')
        return parse_addresses(buffer, interfaces, required.value)
    raise OSError('Adapter address inventory kept changing during the query.')


def read_disks(api=None):
    """Use the existing psutil disk-query semantics without holding Python's GIL.

IOCTL_DISK_PERFORMANCE retrieves/enables the driver's performance counters;
it is the same operation psutil used before this provider. No diskperf command,
registry write, driver installation, or performance-off request is issued.
"""
    _, kernel = api if api is not None else _api()
    result = {}
    invalid = ct.c_void_p(-1).value
    # Preserve the existing psutil Windows physical-device range and identifiers.
    for index in range(33):
        handle = kernel.CreateFileW(rf'\\.\PhysicalDrive{index}', 0, 3, None, 3, 0, None)
        if handle is None or handle == invalid:
            continue
        try:
            size = ct.sizeof(DiskPerformance)
            for attempt in range(6):
                buffer, returned = ct.create_string_buffer(size), U32()
                if kernel.DeviceIoControl(handle, 0x70020, None, 0, buffer, size, ct.byref(returned), None):
                    if not ct.sizeof(DiskPerformance) <= returned.value <= size:
                        raise OSError('Disk performance result is truncated.')
                    row = DiskPerformance.from_buffer_copy(buffer)
                    if row.BytesRead < 0 or row.BytesWritten < 0:
                        raise OSError('Disk performance counters are invalid.')
                    result[f'PhysicalDrive{index}'] = DiskCounters(row.ReadCount, row.WriteCount, row.BytesRead, row.BytesWritten)
                    break
                code = ct.get_last_error()
                if code in (1, 50):  # Driver does not implement these counters.
                    break
                if code in (122, 234) and attempt < 5:
                    size *= 2
                    continue
                raise OSError(f'Disk performance query failed ({code}).')
        finally:
            kernel.CloseHandle(handle)
    return result


class WindowsIoProvider:
    """Single-worker provider. reset() starts a frame, including failure caching."""
    def __init__(self, api=None, clock=time.monotonic):
        self.api = api
        self.clock = clock
        self._frame = {}
        self._addresses_at = None
        self._addresses = None

    def reset(self):
        self._frame.clear()

    def close(self):
        self._frame.clear()
        self._addresses = None
        self._addresses_at = None

    def disk_io_counters(self, perdisk=False, nowrap=False):
        if nowrap:
            raise ValueError('The collector owns counter-reset and wrap baselines.')
        if 'disks' not in self._frame:
            try:
                self._frame['disks'] = read_disks(self.api)
            except Exception as error:
                self._frame['disks'] = error
        values = self._frame['disks']
        if isinstance(values, Exception):
            raise values
        return values if perdisk else (DiskCounters(*(sum(fields) for fields in zip(*values.values()))) if values else None)

    def _interfaces(self):
        if 'interfaces' not in self._frame:
            try:
                self._frame['interfaces'] = read_interfaces(self.api)
            except Exception as error:
                self._frame['interfaces'] = error
        value = self._frame['interfaces']
        if isinstance(value, Exception):
            raise value
        return value

    def _metadata(self, interfaces=None):
        now = self.clock()
        if self._addresses_at is None or now < self._addresses_at or now - self._addresses_at >= 10:
            self._addresses_at = now
            try:
                self._addresses = read_addresses(self._interfaces() if interfaces is None else interfaces, self.api)
            except Exception as error:
                self._addresses = error
        if isinstance(self._addresses, Exception):
            raise OSError('Network adapter membership and addresses unavailable.') from self._addresses
        return self._addresses

    def _selected_interfaces(self):
        interfaces = self._interfaces()
        # Match psutil's IP-bound adapter set. Including every logical stack
        # layer from GetIfTable2 can count the same traffic more than once.
        membership = self._metadata(interfaces)
        return {name: row for name, row in interfaces.items() if name in membership}

    def net_io_counters(self, pernic=False, nowrap=False):
        if nowrap:
            raise ValueError('The collector owns counter-reset and wrap baselines.')
        values = {name: row.counters for name, row in self._selected_interfaces().items()}
        return values if pernic else (NetworkCounters(*(sum(fields) for fields in zip(*values.values()))) if values else None)

    def net_if_stats(self):
        return {name: row.stats for name, row in self._selected_interfaces().items()}

    def net_if_addrs(self):
        return self._metadata()
