"""Violation data structures for the CL static checker."""

from dataclasses import dataclass


@dataclass
class Violation:
    """A single rule violation found by the checker."""

    rule: str          # e.g. "R15", "R_VAR"
    severity: str      # "error" | "warning"
    message: str       # Human-readable description
    file: str          # Source file path
    line: int          # Line number (1-based)
    col: int           # Column offset (0-based)
    context: str = ""  # Surrounding code snippet (optional)

    def __str__(self):
        loc = f"{self.file}:{self.line}:{self.col}"
        return f"{loc}: [{self.severity.upper()}] {self.rule}: {self.message}"
