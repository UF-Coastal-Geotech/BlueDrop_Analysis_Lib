"""Types shared by the drop detectors."""
from dataclasses import dataclass, field


class DetectionError(Exception):
    """A point of a drop (release, impulse start or end) couldn't be found. `criteria` names which one."""

    def __init__(self, criteria, message="Point meeting criteria not found"):
        super().__init__(f"{message}: {criteria}")
        self.criteria = criteria


@dataclass
class DropWindow:
    """
    Sample indices of one drop within a recording. Indices are positions in the recording's arrays.

    Attributes
    ----------
    peak : int
        Sample of the peak deceleration.
    release, impulse_start, impulse_end : int or None
        Sample where the probe was released, where the impact starts, and where it ends. None when not found.
    problems : list of str
        What couldn't be found, empty when the window is complete.
    manual : bool
        True when the indices were picked by hand.
    """
    peak: int
    release: int = None
    impulse_start: int = None
    impulse_end: int = None
    problems: list = field(default_factory=list)
    manual: bool = False

    @property
    def complete(self):
        return None not in (self.release, self.impulse_start, self.impulse_end)
