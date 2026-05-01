"""
Shared utility functions for PyMTL3 models.

This module provides common utility functions that can be imported
by multiple modules without causing circular dependencies.
"""

# Global reference to bridge for unified_print
_global_bridge = None


def set_global_bridge(bridge):
    """Set the global bridge reference for unified_print."""
    global _global_bridge
    _global_bridge = bridge


def unified_print(*args, **kwargs):
    """
    Global unified print function that outputs through gem5's stdout.
    Automatically prepends current tick count.
    Can be called from anywhere including PyMTL3 code.
    Only prints when debug mode is enabled.

    Usage:
        unified_print("Hello", "world")
        # Output: [PyMTL3] Hello world
    """
    # Check if debug is enabled (default to True if not set)
    if _global_bridge is not None:
        if not getattr(_global_bridge, 'debug', True):
            return  # Debug disabled, skip printing

    msg = " ".join(str(arg) for arg in args)

    if _global_bridge is not None:
        tick_count = _global_bridge.tick_count
        formatted_msg = f"[PyMTL3] {msg}"

        if _global_bridge.cpp_print_fn:
            _global_bridge.cpp_print_fn(formatted_msg)
        else:
            print("[fallback print]" + formatted_msg, **kwargs)
    else:
        # Fallback when bridge is not set
        print(f"[tick ?] {msg}", **kwargs)
