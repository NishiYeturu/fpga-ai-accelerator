"""Small synchronous Windows serial adapter. Only Python's standard library is used."""

import ctypes as ct
from contextlib import contextmanager
from ctypes import wintypes as w
import re
import winreg

BAUD = 1_000_000


def board_ports():
    """Match active FT2232 channel B COM ports, ignoring disconnected devices."""
    hklm = winreg.HKEY_LOCAL_MACHINE
    try:
        with winreg.OpenKey(hklm, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
            active = {winreg.EnumValue(key, i)[1].upper()
                      for i in range(winreg.QueryInfoKey(key)[1])}
        found = set()
        with winreg.OpenKey(hklm, r"SYSTEM\CurrentControlSet\Enum\FTDIBUS") as bus:
            for i in range(winreg.QueryInfoKey(bus)[0]):
                dev = winreg.EnumKey(bus, i)
                if not re.fullmatch(r"VID_0403\+PID_6010\+.+B", dev, re.I):
                    continue
                try:
                    with winreg.OpenKey(bus, dev + r"\0000\Device Parameters") as key:
                        port = winreg.QueryValueEx(key, "PortName")[0].upper()
                except FileNotFoundError:
                    continue
                if re.fullmatch(r"COM[0-9]+", port) and port in active:
                    found.add(port)
        return sorted(found)
    except FileNotFoundError:
        return []


class DCB(ct.Structure):
    # Win32 DCB layout. Flags are held together in one DWORD.
    _fields_ = [("length", w.DWORD), ("baud", w.DWORD), ("flags", w.DWORD),
                ("reserved", w.WORD), ("xon_limit", w.WORD), ("xoff_limit", w.WORD),
                ("data_bits", ct.c_uint8), ("parity", ct.c_uint8),
                ("stop_bits", ct.c_uint8), ("chars", ct.c_char * 5),
                ("reserved1", w.WORD)]


_dll = ct.WinDLL("kernel32", use_last_error=True)


def _api(name, result, *params):
    f = getattr(_dll, name)
    f.restype, f.argtypes = result, params
    return f


_open = _api("CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID,
             w.DWORD, w.DWORD, w.HANDLE)
_close = _api("CloseHandle", w.BOOL, w.HANDLE)
_get = _api("GetCommState", w.BOOL, w.HANDLE, ct.POINTER(DCB))
_set = _api("SetCommState", w.BOOL, w.HANDLE, ct.POINTER(DCB))
_purge = _api("PurgeComm", w.BOOL, w.HANDLE, w.DWORD)
_timeouts = _api("SetCommTimeouts", w.BOOL, w.HANDLE, ct.POINTER(w.DWORD))
_read = _api("ReadFile", w.BOOL, w.HANDLE, w.LPVOID, w.DWORD, w.LPDWORD, w.LPVOID)
_write = _api("WriteFile", w.BOOL, w.HANDLE, w.LPVOID, w.DWORD, w.LPDWORD, w.LPVOID)


def _check(ok):
    if not ok:
        raise ct.WinError(ct.get_last_error())


@contextmanager
def session(port):
    """Keep one port open for a sequence of request/reply exchanges."""
    if not re.fullmatch(r"COM[0-9]+", port):
        raise ValueError("Expected a serial port such as COM3")
    handle = _open("\\\\.\\" + port, 0xC0000000, 0, None, 3, 0, None)
    _check(handle != w.HANDLE(-1).value)
    try:
        state = DCB()
        state.length = ct.sizeof(state)
        _check(_get(handle, ct.byref(state)))
        state.baud, state.flags = BAUD, 1  # binary, no flow control
        state.data_bits, state.parity, state.stop_bits = 8, 0, 0  # 8N1
        _check(_set(handle, ct.byref(state)))
        _check(_get(handle, ct.byref(state)))
        if state.baud != BAUD:
            raise OSError(f'Windows reported {state.baud} baud instead of {BAUD}.')
        limits = (w.DWORD * 5)(0, 0, 1500, 0, 1500)
        _check(_timeouts(handle, limits))
        _check(_purge(handle, 8))  # discard old RX bytes on this handle

        def exchange(payload, reply_length=18):
            size = w.DWORD()
            outgoing = ct.create_string_buffer(payload)
            _check(_write(handle, outgoing, len(payload), ct.byref(size), None))
            if size.value != len(payload):
                raise OSError("Incomplete write")
            incoming = ct.create_string_buffer(reply_length)
            _check(_read(handle, incoming, reply_length, ct.byref(size), None))
            return incoming.raw[:size.value]

        yield exchange
    finally:
        _close(handle)


def transfer(port, payload, reply_length):
    """Keep the single-transaction interface used in Step 14."""
    with session(port) as exchange:
        return exchange(payload, reply_length)

