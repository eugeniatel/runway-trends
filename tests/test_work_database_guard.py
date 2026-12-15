"""Work-only commands must not open the inventory through another filename."""

from contextlib import closing, redirect_stderr, redirect_stdout
from io import StringIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import runway
from runway_core import collection, db
from runway_core.evidence import __main__ as evidence
from runway_core.inspection.report import work_file
from runway_core.measurement import __main__ as measurement
from runway_core.observations import __main__ as observations
from runway_core.visual import __main__ as visual


class WorkDatabaseGuard(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        for module in (db, runway):
            override = patch.object(module, "ROOT", self.root)
            override.start()
            self.addCleanup(override.stop)
        self.default = self.root / "runway.sqlite"
        self.alias = self.root / "work.sqlite"

    def test_default_reserved_before_creation_and_after_linking(self):
        self.alias.symlink_to(self.default)
        self.assertTrue(db.is_default_inventory(self.default))
        self.assertTrue(db.is_default_inventory(self.alias))
        self.assertFalse(db.is_default_inventory(self.root / "new.sqlite"))
        self.assertFalse(self.default.exists())
        self.default.touch()
        self.assertTrue(db.is_default_inventory(self.alias))

    def test_distinct_work_file_permitted_even_with_same_name(self):
        self.default.touch()
        other = self.root / "scratch" / self.default.name
        other.parent.mkdir()
        other.touch()
        self.assertFalse(db.is_default_inventory(other))
        self.assertEqual(collection._work_file(other), other)
        self.assertEqual(work_file(other), other)

    def test_hard_link_rejected_before_connect(self):
        self.default.touch()
        os.link(self.default, self.alias)
        with patch.object(db, "connect") as connect:
            for main, args in ((runway.main, ["migrate"]), (runway.main, ["run", "start", "-"]),
                               (evidence.main, ["intake", "-"])):
                stderr = StringIO()
                with self.subTest(main=main, args=args), redirect_stderr(stderr), \
                        patch.object(sys, "argv", ["tool", "--db", str(self.alias), *args]):
                    with self.assertRaises(SystemExit) as error:
                        main()
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn("separate work database", stderr.getvalue())
            for main, cmd in ((observations.main, "install-rules"),
                              (visual.main, "catalog"), (measurement.main, "objectives")):
                with self.subTest(cmd=cmd), patch.object(sys, "argv", ["tool", "--db", str(self.alias), cmd]):
                    with self.assertRaisesRegex(ValueError, "separate work database"):
                        main()
            for check in (collection._work_file, work_file):
                with self.assertRaisesRegex(ValueError, "separate work database"):
                    check(self.alias)
            connect.assert_not_called()

    def test_existing_inventory_reads_remain_available(self):
        with closing(db.connect(self.default, create=True)) as fixture:
            db.migrate(fixture)
            evidence.intake(fixture, evidence.synthetic_case("demo"))
        with patch.object(sys, "argv", ["runway.py", "queue"]), redirect_stdout(StringIO()) as output:
            runway.main()
        self.assertEqual(output.getvalue().strip(), "[]")
        with patch.object(sys, "argv", ["tool", "--db", str(self.default), "registry", "demo"]), \
                patch.object(db, "connect", wraps=db.connect) as connect:
            self.assertEqual(evidence.main()["event"]["event_id"], "demo")
            connect.assert_called_once_with(str(self.default), readonly=True)
        with patch.object(sys, "argv", ["tool", "--db", str(self.default), "coverage"]), \
                patch.object(db, "connect", wraps=db.connect) as connect:
            observations.main()
            connect.assert_called_once_with(self.default, readonly=True)
