"""Generic evidence workflows must not require a publisher adapter."""
from pathlib import Path
import subprocess
import sys
import unittest


class EvidenceImports(unittest.TestCase):
    def test_generic_intake_without_vogue_adapter(self):
        # A fresh interpreter prevents earlier tests from masking eager imports.
        script = """
import sqlite3
import sys
sys.modules["collect_vogue"] = None
from runway_core import db, evidence, inspection

connection = sqlite3.connect(":memory:")
connection.row_factory = sqlite3.Row
db.migrate(connection)
evidence.intake(connection, evidence.synthetic_case())
connection.close()
"""
        result = subprocess.run(
            [sys.executable, "-B", "-E", "-S", "-c", script],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
