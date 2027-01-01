# SPDX-License-Identifier: AGPL-3.0-only
"""The point comes when Python is up and the test is loaded. The run is over when the test is."""

import os
import subprocess
import sys
import unittest

test = unittest.defaultTestLoader.loadTestsFromName("test.test_tracemalloc.TestCAPI.test_tracemalloc_track_race")
subprocess.run(["point"], check=True)
result = unittest.TextTestRunner(verbosity=2).run(test)
sys.stdout.flush()
sys.stderr.flush()
os._exit(not (result.wasSuccessful() and result.testsRun == 1 and not result.skipped))
