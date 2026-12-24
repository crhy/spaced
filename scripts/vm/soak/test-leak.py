#!/usr/bin/env python3
"""Test-only memory leak: allocates MB per minute until killed."""
import sys
import time

mb_per_min = int(sys.argv[1])
end = time.time() + 3600  # run for an hour or until killed

allocated = []
while time.time() < end:
    # Allocate 1 MB per chunk, sleep 60/mb_per_min between chunks.
    allocated.append(bytearray(1024 * 1024))
    time.sleep(60.0 / mb_per_min)