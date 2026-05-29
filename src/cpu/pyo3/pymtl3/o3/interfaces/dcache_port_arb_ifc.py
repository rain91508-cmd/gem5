from dataclasses import (
    dataclass,
    field,
)
from typing import (
    Any,
    Dict,
    List,
)

from ..params import O3Params as P
from .types import (
    FaultInfo,
    PhysRegId,
    RegId,
    _u48,
    _u64,
)


@dataclass
class DCachePortStatus:
    """D-Cache port arbitration status (Section 3.3.20)"""

    dcache_load_ports_free: int = 0
    dcache_store_ports_free: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "dcache_load_ports_free": self.dcache_load_ports_free,
            "dcache_store_ports_free": self.dcache_store_ports_free,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "DCachePortStatus":
        return cls(
            dcache_load_ports_free=d.get("dcache_load_ports_free", 0),
            dcache_store_ports_free=d.get("dcache_store_ports_free", 0),
        )
