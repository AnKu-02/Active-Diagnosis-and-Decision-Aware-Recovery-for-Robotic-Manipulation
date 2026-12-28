"""Offline prototype for stopping a grip-check sequence before any transfer.

TRACE does not wire this into the shelf program or the robot SDK.
"""
from typing import Callable, NoReturn


class GripCheckStopped(Exception):
    """Terminal result of a grip check. Acknowledgment does not verify a grasp."""

    def __init__(self, outcome: str):
        super().__init__(outcome)
        self.outcome = outcome


def stop_after_close_attempt(close: Callable[[], object]) -> NoReturn:
    """Call the injected test double once and always unwind the normal sequence."""
    try:
        acknowledged = close()
    except Exception as exc:
        raise GripCheckStopped("close_error") from exc

    outcome = "close_acknowledged" if acknowledged is True else "close_unconfirmed"
    raise GripCheckStopped(outcome)
