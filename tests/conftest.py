"""Test-run settings shared by every test module (loaded by pytest first).

The suite imports and compiles modules that live under overlays/; any
__pycache__ left there is copied into the ISO, and scripts/check.sh refuses
the build. No bytecode is written during tests, in-process or in the
subprocesses they start.
"""
import os
import sys

sys.dont_write_bytecode = True
os.environ.setdefault('PYTHONDONTWRITEBYTECODE', '1')
