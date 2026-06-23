"""FV-strict rules for Z3 automation.

These rules enforce additional constraints beyond the base CL checker rules
that make CL models mechanically translatable to Z3 SMT constraints.

When --fv-strict is enabled, these rules CANNOT be waived with
# cl_check: allow comments.
"""

from .r_fv01_no_while_strict import RFV01NoWhileStrict
from .r_fv02_range_constant_bound import RFV02RangeConstantBound
from .r_fv03_no_pop_strict import RFV03NoPopStrict
from .r_fv04_no_comprehensions import RFV04NoComprehensions
from .r_fv05_no_next_in_callee import RFV05NoNextInCallee
from .r_fv06_cfg_immutable import RFV06CfgImmutable
from .r_fv07_state_array_sized import RFV07StateArraySized
from .r_fv08_pure_update_ff import RFV08PureUpdateFF
from .r_fv09_no_z3_if_call import RFV09NoZ3IfCall
from .r_fv10_permutation_array_invariant import RFV10PermutationArrayInvariant
from .r_fv11_array_const_dim import RFV11ArrayConstDim
from .r_fv12_init_const import RFV12InitConst

FV_STRICT_RULES = {
    "R_FV01": RFV01NoWhileStrict,
    "R_FV02": RFV02RangeConstantBound,
    "R_FV03": RFV03NoPopStrict,
    "R_FV04": RFV04NoComprehensions,
    "R_FV05": RFV05NoNextInCallee,
    "R_FV06": RFV06CfgImmutable,
    "R_FV07": RFV07StateArraySized,
    "R_FV08": RFV08PureUpdateFF,
    "R_FV09": RFV09NoZ3IfCall,
    "R_FV10": RFV10PermutationArrayInvariant,
    "R_FV11": RFV11ArrayConstDim,
    "R_FV12": RFV12InitConst,
}
