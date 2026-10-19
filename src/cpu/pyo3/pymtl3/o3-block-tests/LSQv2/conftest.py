"""Shared fixtures for LSQv2 block tests.

This directory holds SPEC-TEXT tests (Block §7 obligations such as W0),
not DUT simulation tests: they read the spec Markdown and assert on it.
They need no PyMTL3, no DUT, and no ``o3`` package — so this conftest
deliberately does NOT import pymtl3 or wire the ``o3`` module (unlike
the sibling DUT-test dirs). Keep it that way: the W0 test must run
wherever the spec tree is checked out, including environments without
pymtl3 installed.
"""
