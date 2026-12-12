"""Retain the Windows process exit status while a stop is in flight."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from ...domain.lifecycle import LaunchEvidence, LifecycleFailure


@contextmanager
def watch_process_exit(evidence: LaunchEvidence) -> Iterator[Callable[[], int | None]]:
    """Hold a process handle until the stop adapter can read its exit code."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL

    handle = kernel.OpenProcess(0x1000, False, evidence.pid)
    if not handle:
        raise LifecycleFailure(
            "PROCESS_STATE_UNKNOWN",
            "DayZ-ServerMan could not open the server process to verify its shutdown.",
            retryable=True,
        )

    def verify_exit() -> int | None:
        code = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
            raise LifecycleFailure("STOP_METHOD_UNPROVEN", "The DayZ shutdown result could not be verified.")
        # DayZ 1.30 returns -1 on a logged successful termination.
        # A crash while closing does not undo the stop, so the caller gets the code to report
        return None if code.value in (0, 0xFFFFFFFF) else int(code.value)

    try:
        yield verify_exit
    finally:
        kernel.CloseHandle(handle)
