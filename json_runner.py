"""Test runner that records the outcome of every test to a JSON file.

Used by run_tests.sh via:  manage.py test --testrunner=json_runner.JsonRunner
The output path comes from the TEST_RESULTS_JSON environment variable.
It wraps InvenTree's own runner, so behaviour is otherwise unchanged.
"""
import json
import os
import unittest

from django_slowtests.testrunner import DiscoverSlowestTestsRunner

RECORDS = []


def _id(test):
    try:
        return test.id()
    except Exception:
        return str(test)


class RecordingResult(unittest.TextTestResult):
    def addSuccess(self, test):
        RECORDS.append((_id(test), 'passed'))
        super().addSuccess(test)

    def addFailure(self, test, err):
        RECORDS.append((_id(test), 'failed'))
        super().addFailure(test, err)

    def addError(self, test, err):
        # setUpClass errors arrive here with a description, not a test id
        RECORDS.append((_id(test), 'error'))
        super().addError(test, err)

    def addSkip(self, test, reason):
        RECORDS.append((_id(test), 'skipped'))
        super().addSkip(test, reason)

    def stopTestRun(self):
        super().stopTestRun()
        out = os.environ.get('TEST_RESULTS_JSON')
        if out:
            with open(out, 'w') as f:
                json.dump(RECORDS, f)


class JsonRunner(DiscoverSlowestTestsRunner):
    def get_resultclass(self):
        return RecordingResult