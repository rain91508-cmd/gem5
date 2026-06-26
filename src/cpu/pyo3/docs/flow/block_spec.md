for each block in , create parallel tasks for each block that do the following:
1. create a block level spec in  
2. the block spec should document the detailed functionality of the block, the description should contain enough info for a full functionality implmenetation.
3. the block spec should document the interaction with interfaces of the block
4. the block spec should document any timing info w.r.t the interfaces
5. all the spec content should be based on the c++ version of the same block in o3
6. the spec should be hardware implementation friendly
7. should keep the spec internally consistent and consistent with the top level spec
8. avoid redundancy, and keep the spec clear for understanding


the goal is to optimize the BAC_Block_Spec.md :

1. find the note or recommandations in the block spec, that's related to the top level spec HW_Friendly_O3_Architecture_Spec.md or other block spec, and cross check if those recommandtions are applied or not.

2. check internal consistancy, clarity and no duplication

3. as BPredUnit_Block_Spec.md is reviewed earilier and assume its more accurate. Is there any conflict recommandations with BPredUnit_Block_Spec.md ?

4. does other block spec or the top spec need update according to the BPredUnit_Block_Spec.md recommandations? and apply those updates.

5. for all applied changes, does the orignal recomnmandtion in BPredUnit_Block_Spec.md updated to reflect the current status?


in, is there any HW implementation design options to make? guide me through those options to make decisions for the PyMTL3 CL implmenetation, and update the spec with those choices


the goal is to optimize the :
1. find the note or recommandations in the block spec, that's related to the top level spec  or other block spec, and cross check if those recommandtions are applied or not.  as  is reviewed earilier and assume is more accurate when there're any conflict recommandations with 
2. check internal consistancy, clarity and no duplication


--------------------------------------------------------------------
extract a PyMTL3 CL model spec at block_spec_cl from FreeList_Block_Spec.md or directly from gem5 c++ code. the spec should be concise and clear, without any unnecessary information for CL implementation such as legacy function or interface, change history and etc. The spec should follow template like Fetch_Block_Spec.md .   the spec should be hardware implementation friendly.  keep the spec internally consistent and consistent with the top level spec O3_Control_Spec.md


--------------------------------------------------------------------
review FreeList_Block_Spec.md against its gem5 block spec at block_spec_gem5 . and check:

1. if all functionality / interface / states are covered

2. if the control or data flow is correct with gem5 spec or c++

3. if the spec is internally consistent, and consistent with upper level spec O3_Control_Spec.md and HW_Friendly_O3_Architecture_Spec.md


-----------------------------------------------------------------------------------
review `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/FUPool_Block_Spec.md` `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/IEW_Block_Spec.md` `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/IQ_Block_Spec.md` `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/LSQ_Block_Spec.md` `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/MemDepUnit_Block_Spec.md` `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/PhysRegFile_Block_Spec.md` `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/Scoreboard_Block_Spec.md` against its gem5 block spec at `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_gem5` . and check:

1. if all functionality / interface / states are covered

2. if the control or data flow is correct with gem5 spec or c++

3. if the spec is internally consistent, and consistent with upper level spec  `/home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/O3_Execution_Spec.md` . 

4. is the spec hardware implementation friendly? 

5. is it concise and clear, without any unnecessary information for CL implementation such as legacy function or interface, change history and etc

each spec review use one sub-agent and write its block's review in `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3e_2` .


here're reviews of current CL block spec: `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3e_2` . use sub-agent for each block to independently investigate and response to the issues found. And try to resolve:
1. any conflict indicated by the review is valid or not? which block spec's proposal is more hardware implementation friendly?
2. if any other issue found by the review is valid or not. is this derviation from gem5 due to adaptation to hardware implementation? if so, does the deviation make sense? If not, does the spec need update?
Each agent write the response to `/home/cp/gem5/src/cpu/pyo3/docs/reviews/o3e2_response` . `grill-with-docs` And the main agent go through hard to decide issues with me to resolve them. Then content and adr should be updated to `/home/cp/gem5/src/cpu/pyo3/docs/changes/o3_execute`





