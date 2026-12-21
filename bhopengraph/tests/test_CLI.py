import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TestValidationCLI(unittest.TestCase):
    def test_validation_exit_status_and_json(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "payload.json"
            cases = (
                (None, False),
                (b"{", False),
                (b'{"graph":{"nodes":[],"edges":[{}]}}', False),
                (b"\xff", False),
                (b'{"graph":{"nodes":[],"edges":[]}}', True),
            )
            for payload, expected_valid in cases:
                with self.subTest(payload=payload):
                    if payload is not None:
                        path.write_bytes(payload)
                    result = subprocess.run(
                        [
                            sys.executable,
                            "-m",
                            "bhopengraph",
                            "--debug",
                            "validate",
                            "--file",
                            str(path),
                            "--json",
                        ],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(result.returncode, 0 if expected_valid else 1)
                    report = json.loads(result.stdout)
                    self.assertIs(report["valid"], expected_valid)
                    self.assertEqual(bool(report["errors"]), not expected_valid)
