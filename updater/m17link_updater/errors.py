# SPDX-License-Identifier: MIT
"""One error type, in the fp31.event shape: stable English code, engineering detail, and what happened to the radio."""

NOT_STARTED, FAILED, UNKNOWN = "not_started", "failed", "unknown"


class UpdateError(Exception):
    def __init__(self, code, detail="", outcome=NOT_STARTED, retryable=False):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail, self.outcome, self.retryable = code, detail, outcome, retryable

    def as_dict(self):
        return {"code": self.code, "detail": self.detail, "retryable": self.retryable, "outcome": self.outcome}


class Cancelled(Exception):
    """The operator cancelled. Deliberately not a tool error, so that nothing in the tool retries it."""
