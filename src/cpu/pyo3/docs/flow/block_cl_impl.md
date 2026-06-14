the goal is to implement full functionality of  and its sub-blocks according to its spec . The implementation follow those requirements:

1. the implementation should follow cycle level PyMTL modeling guidelines

2. write testplan in that using the test-driven-development and writing-plans skills. And the testplan should cover full functionality in the block spec

3. execute the testplan and implementation using the test-driven-development skills, and the test related code should be in  sub-folder with the block's name. and follow test guidelines in pymtl3 skill 

additional requirement when implementing the PyMTL3 components:
1. if the block has sub-blocks, create PyMTL3 components for the sub-blocks based on the spec. Each sub-component should have its own python files.

2. if the block has sub-blocks, create PyMTL3 CL interfaces for each sub-components. The interfaces should follow the interfaces defined in the block spec. Each interface should have its own argument and return data class. The fields of the class should follow the spec and with comments from the spec. Each interface should be defined its own python files.

3. the interface signals defination should follow design choices made in the spec. Signals not related or used in the design choices should be omited.

4. implement functionality of the component and its sub-components. special attention should be made to correctly implement the cycle timing behavior by using the  update_ff and update_once PyMTL3 decorators. @update can also be used when needed, but update_once is preferred.

5. The functionality should be aligned with the spec. anything not clear, should refer to the c++ version of the o3 as a reference.

6. the PyMTL3 code should have comments and reference to its spec for clear understanding


first do a comprehesive review using the grill-with-docs skills to analyze how to do the implementation. Guide me through any questions you have to clarify them. then start implmentation.

second, review the PyMTL3 implmentation and cross check with block spec if all functionality are done. If gaps are found, update the testplan and implement the gaps using test-driven-development skills. start new round of review and implemention until all gaps are fixed.
