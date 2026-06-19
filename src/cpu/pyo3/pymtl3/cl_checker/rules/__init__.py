"""CL Checker Rules — abstract base class and rule registry."""

from abc import ABC, abstractmethod
from typing import List

from ..violations import Violation
from ..ast_utils import ComponentInfo


class Rule(ABC):
    """Abstract base class for all CL checker rules."""

    @abstractmethod
    def check(self, comp: ComponentInfo, source_lines: List[str]) -> List[Violation]:
        """Run this rule against a component and return violations."""
        pass
