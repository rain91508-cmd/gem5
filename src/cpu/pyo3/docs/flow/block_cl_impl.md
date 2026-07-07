the goal is to implement full functionality of  `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md` and its sub-blocks according to its spec . The implementation follow those requirements:

1. the implementation should follow cycle level PyMTL modeling guidelines `pymtl3-modeling` and created at `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3` 

2. write testplan in that using the  `test-driven-development` and `writing-plans` . And the testplan should cover full functionality in the block spec

3. execute the testplan and implementation using the `pymtl3-modeling` , and the test related code should be in  `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests` sub-folder with the block's name. and follow test guidelines in pymtl3 skill and mind the pitfalls at `/home/cp/gem5/.trae/skills/pymtl3-modeling/CL_TEST_DEBUG_PITFALLS.md` 

additional requirement when implementing the PyMTL3 components:
1. if the block has sub-blocks, create PyMTL3 components for the sub-blocks based on the spec. Each sub-component should have its own python files. implementation should be made to 

2. if the block has sub-blocks, create PyMTL3 CL interfaces for each sub-components. The interfaces should follow the interfaces defined in the block spec. Each interface should have its own argument and return data class. The fields of the class should follow the spec and with comments from the spec. Each interface should be defined its own python files.

3. the interface signals defination should follow design choices made in the spec. Signals not related or used in the design choices should be omited.

4. implement functionality of the component and its sub-components. special attention should be made to correctly implement the cycle timing behavior by using the  update_ff and update_once PyMTL3 decorators. Use the 5-layer design pattern defined in the PyMTL3 skills

5. The functionality should be aligned with the spec. anything not clear, should refer to the gem5 block spec at  `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_gem5` or c++ version of the o3 as a reference.

6. the PyMTL3 code should have comments and reference to its spec for clear understanding
7. the implemented CL code should pass cl_checker --fv-strict at `/home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker` without adding waiver except for rule R30

first do a comprehesive review using the grill-with-docs skills to analyze how to do the implementation. Guide me through any questions you have to clarify them. then start implmentation. The previous grill sessions are at /home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute

second, review the PyMTL3 implmentation and cross check with block spec if all functionality are done. If gaps are found, update the testplan and implement the gaps using skills. start new round of review and implemention until all gaps are fixed.

-------------------------------------------------------

run cl_check `/home/cp/gem5/src/cpu/pyo3/pymtl3/cl_checker` with --fv-strict on `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3/o3_control_cl.py` and all its sub-blocks, and properly fix issues (except R30) found based on analysis per `pymtl3-modeling` and cl_check recommandations. No shortcut or simplication or cl_check waiver allowed.

-------------------------------------------------------
run block tests from `/home/cp/gem5/src/cpu/pyo3/pymtl3/o3-block-tests` , and properly fix all failures by fix bug in CL model `pymtl3-modeling` or update test cases. No shortcut or simplication allowed. mind the debug pitfalls from `/home/cp/gem5/.trae/skills/pymtl3-modeling/CL_TEST_DEBUG_PITFALLS.md`
