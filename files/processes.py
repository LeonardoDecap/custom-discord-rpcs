"""Silent Windows process enumeration, using the native Toolhelp API only."""
import ctypes as c
from ctypes import wintypes as w

kernel = c.WinDLL('kernel32', use_last_error=True)


class PROCESSENTRY32(c.Structure):
    _fields_ = [('dwSize', w.DWORD), ('cntUsage', w.DWORD), ('th32ProcessID', w.DWORD),
                ('th32DefaultHeapID', c.c_size_t), ('th32ModuleID', w.DWORD),
                ('cntThreads', w.DWORD), ('th32ParentProcessID', w.DWORD),
                ('pcPriClassBase', w.LONG), ('dwFlags', w.DWORD), ('szExeFile', w.WCHAR * 260)]


kernel.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
kernel.CreateToolhelp32Snapshot.restype = w.HANDLE
kernel.Process32FirstW.argtypes = [w.HANDLE, c.POINTER(PROCESSENTRY32)]
kernel.Process32FirstW.restype = w.BOOL
kernel.Process32NextW.argtypes = [w.HANDLE, c.POINTER(PROCESSENTRY32)]
kernel.Process32NextW.restype = w.BOOL
kernel.CloseHandle.argtypes = [w.HANDLE]
kernel.CloseHandle.restype = w.BOOL


def running_process_names():
    """Return a set of lower-case executable names currently running."""
    handle = kernel.CreateToolhelp32Snapshot(2, 0)
    if handle == c.c_void_p(-1).value:
        raise c.WinError(c.get_last_error())
    names = set()
    try:
        entry = PROCESSENTRY32()
        entry.dwSize = c.sizeof(entry)
        found = kernel.Process32FirstW(handle, c.byref(entry))
        while found:
            names.add(entry.szExeFile.casefold())
            found = kernel.Process32NextW(handle, c.byref(entry))
        if c.get_last_error() not in (0, 18):
            raise c.WinError(c.get_last_error())
        return names
    finally:
        kernel.CloseHandle(handle)


def is_process_running(executable):
    name = executable.casefold()
    if not name.endswith('.exe'):
        name += '.exe'
    return name in running_process_names()
