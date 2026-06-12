"""Conditional predictor base class.

_CheckpointSRAM has been replaced by StorageManager (storage_manager_cl.py).
See Frontend_Block_Spec.md Section 2.2 for the new unified storage design.

All sub-predictors (bimodal, gshare, tage, indirect_pred) now use
StorageManager directly instead of _CheckpointSRAM.
"""
