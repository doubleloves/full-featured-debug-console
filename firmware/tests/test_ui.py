"""Run the C UI model/font tests (ui.c) through the unittest report.

The binary is built by `make -C firmware ui-build` (a prerequisite of
`make -C firmware test`). Each C case is exposed as one unittest test.
Set UDB_UI_TEST_BIN to point at another build.
"""

import os
import subprocess
import unittest

_BINARY = os.environ.get("UDB_UI_TEST_BIN") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "build-host",
    "udb_ui_tests",
)


def _list_cases():
    if not os.path.isfile(_BINARY):
        return []
    try:
        proc = subprocess.run(
            [_BINARY, "--list"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


CASES = _list_cases()


class UiTestBinaryTests(unittest.TestCase):
    def test_ui_binary_is_built(self):
        self.assertTrue(
            os.path.isfile(_BINARY),
            "UI test binary missing at %s; run `make -C firmware ui-build` "
            "(or `make -C firmware test`)" % _BINARY,
        )

    def test_ui_cases_are_discovered(self):
        self.assertTrue(
            CASES,
            "no UI cases discovered from %s; run `make -C firmware ui-test` "
            "and inspect its output" % _BINARY,
        )


def _make_case_test(case_name):
    def test(self):
        try:
            proc = subprocess.run(
                [_BINARY, "--run", case_name],
                capture_output=True,
                text=True,
                timeout=10,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.fail("could not run UI test %s: %s" % (case_name, exc))
        detail = (
            "UI test %s failed (rc=%s)\nstdout:\n%s\nstderr:\n%s"
            % (case_name, proc.returncode, proc.stdout, proc.stderr)
        )
        self.assertEqual(proc.returncode, 0, detail)
        self.assertIn("ok - " + case_name, proc.stdout, detail)

    return test


for _index, _case_name in enumerate(CASES):
    setattr(
        UiTestBinaryTests,
        "test_ui_%02d_%s" % (_index + 1, _case_name),
        _make_case_test(_case_name),
    )


if __name__ == "__main__":
    unittest.main()
