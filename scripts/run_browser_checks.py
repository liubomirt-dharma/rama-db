"""Run selected unittest cases and expose their tracebacks in GitHub check annotations."""
import os
import sys
import unittest

suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
result = unittest.TextTestRunner(verbosity=2).run(suite)
if os.environ.get("GITHUB_ACTIONS"):
    for case, traceback in result.failures + result.errors:
        message = traceback.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::error title={case.id()}::{message}")
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a") as summary:
        print(f"Ran {result.testsRun} tests, {len(result.failures)} failures, {len(result.errors)} errors.", file=summary)
sys.exit(0 if result.wasSuccessful() else 1)
