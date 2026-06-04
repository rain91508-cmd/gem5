update the pyMTL3 interfaces in, so that the arguments and return are python dataclass, not dict. use if there's any c++ changes, and use  for testing. when testing use the simplepipelineCL. the dataclass defines should be in a seperate file

the goal is to create a o3 pipeline called O3CoreCL that can replace the . The O3 cpu should be based on the spec . The o3 pipeline should be created under . Please follow those steps:
1. create PyMTL3 components based on blocks in the spec. The hierchy of the components in the O3Core CL should follow the spec. Each component should have its own python files.
2. create PyMTL3 CL interfaces for each components. The interfaces should follow the interfaces defined in the spec. Each interface should have its own argument and return data class. The fields of the class should follow the spec and with comments from the spec. Each interface should be defined its own python files.
3. the  O3CoreCL should have interface that can connects to the interfaces already in the PyO3CPUCL
4. the newly created components should not contain function implementations. instead interface functions and connection should  be defined.
5. anything not clear, should refer to the c++ version of the o3 as a reference. 
now do a comprehesive review to check if the generated component and interfaces matches the spec and requirements


the goal is to create a o3 pipeline called O3CoreCL that can replace the . The O3 cpu should be based on the spec . The o3 pipeline should be created under . Please follow those steps:
1. create PyMTL3 components based on blocks in the spec. The hierchy of the components in the O3Core CL should follow the spec. Each component should have its own python files.
2. create PyMTL3 CL interfaces for each components. The interfaces should follow the interfaces defined in the spec. Each interface should have its own argument and return data class. The fields of the class should follow the spec and with comments from the spec. Each interface should be defined its own python files.
3. the  O3CoreCL should have interface that can connects to the interfaces already in the PyO3CPUCL
4. the newly created components should not contain function implementations. instead interface functions and connection should  be defined.
5. anything not clear, should refer to the c++ version of the o3 as a reference. 
Now analyze the task and raise questions or option choices.
