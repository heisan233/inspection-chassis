from enum import Enum


class State(str, Enum):
    IDLE = "IDLE"
    SELF_CHECK = "SELF_CHECK"
    NAVIGATING = "NAVIGATING"
    LIFTING = "LIFTING"
    INSPECTING = "INSPECTING"
    PROCESSING = "PROCESSING"
    NOTIFYING = "NOTIFYING"
    PAUSED = "PAUSED"
    CANCELLED = "CANCELLED"
    ERROR = "ERROR"
    COMPLETED = "COMPLETED"


class Cancelled(Exception):
    pass
