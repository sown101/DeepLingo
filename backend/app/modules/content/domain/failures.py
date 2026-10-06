"""Vendor-neutral Content execution failure policy (not learner assessment)."""
from dataclasses import dataclass
from enum import Enum


class ContentFailureClass(str, Enum):
    TRANSIENT = "transient"
    PERMANENT = "permanent"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ContentFailure:
    category: ContentFailureClass
    code: str
    explicit_retry: bool = False

    @property
    def automatic_retry(self) -> bool:
        return self.category == ContentFailureClass.TRANSIENT


def execution_limit(stage: str) -> int:
    if stage not in {"transcript", "learning_preparation"}:
        raise ValueError("Unsupported Content stage")
    return 4 if stage == "transcript" else 3


def retry_delay(stage: str, epoch: int, failure: ContentFailure) -> int | None:
    if epoch < 1:
        raise ValueError("Execution claim epoch must be positive")
    if not failure.automatic_retry or epoch >= execution_limit(stage):
        return None
    return 60 * (2 ** (epoch - 1))
