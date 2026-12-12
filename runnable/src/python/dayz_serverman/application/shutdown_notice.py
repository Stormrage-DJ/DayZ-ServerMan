"""Notice for a stop in which DayZ crashed while it closed."""

from __future__ import annotations

from collections.abc import Mapping


def shutdown_crash_notice(result: object) -> str | None:
    """Return the text that follows the success line when DayZ crashed while closing, else None.

    frontend/operation_results.js words the same notice.
    """
    code = result.get("exit_code") if isinstance(result, Mapping) else None
    if not isinstance(code, int):
        return None
    return (f"DayZ crashed while it closed (Windows code 0x{code:08X}). The server is stopped. "
            "Check the server crash log, because the last changes to the world can be missing.")
