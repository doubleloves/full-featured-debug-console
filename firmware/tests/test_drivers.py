"""Run the C driver unit tests (udb_i2c / udb_ina226 / udb_mcp23017) in unittest.

The authoritative driver tests are the C tests in tests/driver_tests.c, using
the deterministic fake bus in tests/fake_i2c.c. This module exposes each C case
as an individual unittest test by asking the built binary for its case list
(--list) and running one case per test (--run <name>). That keeps the driver
tests visible in the normal `make -C firmware test` unittest report alongside
the JSONL protocol tests.

The binary is built by `make -C firmware driver-test` (also a prerequisite of
`make -C firmware test`). Set UDB_DRIVER_TEST_BIN to point at another build.
"""

import os
import subprocess
import unittest

_BINARY = os.environ.get("UDB_DRIVER_TEST_BIN") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "build-host",
    "udb_driver_tests",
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


class DriverTestBinaryTests(unittest.TestCase):
    """Sanity checks for the driver test binary itself."""

    def test_driver_binary_is_built(self):
        self.assertTrue(
            os.path.isfile(_BINARY),
            "driver test binary missing at %s; run `make -C firmware driver-build` "
            "(or `make -C firmware test`)" % _BINARY,
        )

    def test_driver_cases_are_discovered(self):
        self.assertTrue(
            CASES,
            "no driver cases discovered from %s; run `make -C firmware driver-test` "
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
            self.fail("could not run driver test %s: %s" % (case_name, exc))
        detail = (
            "driver test %s failed (rc=%s)\nstdout:\n%s\nstderr:\n%s"
            % (case_name, proc.returncode, proc.stdout, proc.stderr)
        )
        self.assertEqual(proc.returncode, 0, detail)
        self.assertIn("ok - " + case_name, proc.stdout, detail)

    return test


for _index, _case_name in enumerate(CASES):
    setattr(
        DriverTestBinaryTests,
        "test_driver_%02d_%s" % (_index + 1, _case_name),
        _make_case_test(_case_name),
    )


if __name__ == "__main__":
    unittest.main()
