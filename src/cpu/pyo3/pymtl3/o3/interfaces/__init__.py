# O3 pipeline interfaces
# BPU internal sub-component interfaces
from .bpu_btb_ifc import (
    BTBAccessReq,
    BTBAccessResp,
    BTBLookupReq,
    BTBLookupResp,
    BTBUpdateReq,
)
from .bpu_btb_lookup_ifc import (
    BPUBTBLookupReq,
    BPUBTBLookupResp,
)
from .bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredPlaceholderReq,
    CPredPlaceholderResp,
    CPredSquashReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)
from .bpu_insert_ifc import BPUInsertReq
from .bpu_ipred_ifc import (
    IPredCommitReq,
    IPredCorrectReq,
    IPredLookupReq,
    IPredLookupResp,
    IPredSpecUpdateReq,
    IPredSquashReq,
)
from .bpu_placeholder_ifc import (
    BPUPlaceholderReq,
    BPUPlaceholderResp,
)

# BPU external interfaces (BAC <-> BPU)
from .bpu_predict_ifc import (
    BPUPredictReq,
    BPUPredictResp,
)
from .bpu_ras_ifc import (
    RASCommitReq,
    RASPopReq,
    RASPopResp,
    RASPushReq,
    RASPushResp,
    RASSquashReq,
)
from .bpu_squash_ifc import BPUSquashReq
from .bpu_update_ifc import BPUUpdateReq
from .fetch_bac_ifc import (
    BACToFetchResteerResp,
    FetchToBACResteerReq,
)
from .per_thread_fetch_ifc import (
    PerThreadFetchTickReq,
    PerThreadFetchTickResp,
)
from .renamemap_checkpoint_ifc import (
    RenameMapCheckpointRestoreReq,
    RenameMapCheckpointRestoreResp,
    RenameMapCheckpointSaveReq,
    RenameMapCheckpointSaveResp,
)
