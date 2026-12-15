"""Exercise the shared Phase 4 contract and local CLI, without claiming model performance."""

import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from runway_core import observations as obs, visual
from runway_core.observations.definitions import DEFINITIONS
from runway_core.visual.domains import assess, load
from .test_phase4a_visual import EVENT, VisualCase


class Catalog(unittest.TestCase):
    def test_all_available_examples_and_exact_starters(self):
        catalog = visual.catalog()
        self.assertEqual(set(catalog["domains"]) | set(catalog["missing"]), set(visual.DOMAINS))
        for domain, features in catalog["domains"].items():
            mod = load(domain)
            for feature in features:
                if feature in DEFINITIONS:
                    self.assertEqual(mod.FEATURES[feature], DEFINITIONS[feature])
                else:
                    self.assertTrue(feature.startswith(domain + "_"))
            examples = mod.examples()
            self.assertEqual(examples, mod.examples())
            statuses = set()
            for sample in examples:
                with self.subTest(domain=domain, feature=sample["feature_id"]):
                    cues = json.loads(json.dumps(sample["cues"], allow_nan=False))
                    answer = assess(domain, sample["feature_id"], cues)
                    self.assertEqual(answer, assess(domain, sample["feature_id"], cues))
                    self.assertEqual(cues, sample["cues"])
                    self.assertEqual(answer["status"], sample["expected_status"])
                    statuses.add(answer["status"])
            self.assertIn("present", statuses)
            self.assertTrue(statuses.intersection({"indeterminate", "not_observable", "not_examined",
                                                   "conflicting"}))

    def test_missing_requested_domain_fails_and_broken_internal_import_propagates(self):
        with patch("runway_core.visual.domains.import_module",
                   side_effect=ModuleNotFoundError(name="runway_core.beauty")):
            with self.assertRaisesRegex(ValueError, "Missing visual domains"):
                visual.catalog(["beauty"])
        with patch("runway_core.visual.domains.import_module", side_effect=ModuleNotFoundError(name="nested")):
            with self.assertRaises(ModuleNotFoundError):
                visual.catalog(["beauty"])
        with self.assertRaisesRegex(ValueError, "Unknown"):
            visual.catalog(["unregistered"])

    def test_catalog_reports_unrequested_missing_package(self):
        with patch("runway_core.visual.domains.load", side_effect=lambda k: None if k == "beauty" else load(k)):
            result = visual.catalog()
        self.assertIn("beauty", result["missing"])
        self.assertNotIn("beauty", result["domains"])


class Domains(VisualCase):
    def test_existing_participants_and_all_five_domains(self):
        self.add("strap", "component")
        self.add("nail", "region")
        self.add("band", "layer")
        self.add("under", "layer")
        obs.add_relationship(self.db, EVENT, "connection", "attachment", ["strap", "shoe"])
        obs.add_relationship(self.db, EVENT, "order", "layering", ["band", "under"])
        for key, domain, feature, entity, region, zone, clue in [
                ("join", "geometry", "attachment", "connection", "strap", "ankles_feet",
                 "Joined strap edges traced"),
                ("order", "styling", "layering", "order", "waist", "waist_hips",
                 "The returning edge establishes band outside the underlayer"),
                ("nail", "beauty", "regional_beauty", "nail", "left great toenail", "nails",
                 "Red field on the first toenail"),
                ("field", "surfaces", "surfaces_color_field", "strap", "strap", "ankles_feet",
                 "Bounded color field against the upper in even light")]:
            self.question(key, feature, entity, domain, region=region, zone=zone)
            if feature == "surfaces_color_field":
                cues = dict(localized_color=True, anchored_boundary=True, lighting_checked=True)
            else:
                cues = next(row["cues"] for row in load(domain).examples()
                            if row["feature_id"] == feature and row["expected_status"] == "present")
            link = dict(view="v1", side="left", visibility="clear", clue=clue)
            self.fixture["verification"]["readings"].append(dict(link, zone=zone))
            stage = "relationships" if key in ("join", "order") else "features"
            self.fixture[stage + "/" + key] = dict(cues=cues, evidence=[dict(link, role="support")])
            self.fixture["check/" + key] = dict(verdict="consistent", reason=clue)

        model = visual.FixtureAdapter(self.fixture)
        with patch.object(model, "respond", wraps=model.respond) as calls:
            state = visual.run(self.db, self.plan, model)
        questions = {c.args[0]["call"]: c.args[0]["context"] for c in calls.call_args_list}
        self.assertEqual([p["entity_id"] for p in questions["relationships/order"]["participants"]],
                         ["band", "under"])
        self.assertEqual([p["entity_id"] for p in questions["relationships/join"]["participants"]],
                         ["shoe", "strap"])
        rows = obs.current(self.db, EVENT)
        self.assertEqual(len(rows), 5)
        self.assertEqual({r["status"] for r in rows}, {"present"})
        self.assertEqual({r["run_id"] for r in rows}, {state["run_id"]})
        self.assertFalse(obs.current(self.db, EVENT, stage="adjudication"))

    def test_different_predicate_or_answer_overriding_scope_rejected(self):
        self.add("strap", "component")
        obs.add_relationship(self.db, EVENT, "connection", "attachment", ["strap", "shoe"])
        self.question("join", "layering", "connection", "styling")
        with self.assertRaisesRegex(ValueError, "predicate"):
            self.execute()
        self.plan["questions"].pop()
        with patch.object(load("garments"), "assess",
                          return_value=dict(status="present", reason="fixture", stage="adjudication")):
            with self.assertRaisesRegex(ValueError, "Invalid domain answer"):
                self.execute()
        self.assertFalse(obs.current(self.db, EVENT))

    def test_catalog_install_replay(self):
        self.assertEqual(visual.install_rules(self.db)["revisions"], self.versions)
        self.assertEqual(self.db.execute("SELECT count(*) FROM obs_rules").fetchone()[0],
                         len(set(self.versions) | set(DEFINITIONS)))


class Cli(VisualCase):
    def command(self, *args, fail=False, path=None):
        flags = [] if path is False else ["--db", str(path or self.path)]
        result = subprocess.run([sys.executable, "-B", "-E", "-S", "-m", "runway_core.visual",
                                 *flags, *map(str, args)], capture_output=True, text=True)
        if fail:
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_explicit_db_and_rolling_cli_run(self):
        self.assertIn("--db", self.command("catalog", path=False, fail=True))
        self.assertIn("separate work", self.command("status", "no", path="runway.sqlite", fail=True))
        path = self.root / "missing.sqlite"
        self.command("catalog", path=path, fail=True)
        self.assertFalse(path.exists())
        self.assertEqual(len(self.command("prompts")["passes"]), 8)
        self.assertIn("toe_exposure", self.command("install-rules")["revisions"])
        self.assertIn("garments", self.command("catalog")["domains"])
        example = self.command("example")
        files = {}
        for key in ("plan", "fixture"):
            files[key] = self.root / (key + ".json")
            files[key].write_text(json.dumps(example[key]), encoding="utf-8")
        flags = ["--fixture", files["fixture"]]
        run_id = self.command("start", files["plan"], *flags)["run_id"]
        partial = self.command("run", files["plan"], *flags, "--through", "sweep")
        self.assertEqual((partial["run_id"], partial["next_step"]), (run_id, "boundaries"))
        result = self.command("resume", run_id, *flags)
        self.assertEqual(result["current_drafts"], {"left": True})
        self.assertEqual(self.command("status", run_id)["status"], "completed")
        self.assertEqual(self.command("run", files["plan"], *flags), result)
        self.assertEqual(len(obs.history(self.db, EVENT)), 1)

    def test_json_lines_transport(self):
        plan = self.root / "plan.json"
        plan.write_text(json.dumps(self.plan), encoding="utf-8")
        command = [sys.executable, "-B", "-E", "-S", "-m", "runway_core.visual", "--db",
                   str(self.path), "run", str(plan), "--stdio", "local-test"]
        with subprocess.Popen(command, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as proc:
            for line in proc.stdout:
                request = json.loads(line)
                if "call" not in request:
                    self.assertEqual(request["status"], "completed")
                    break
                reply = dict(request_id=request["request_id"], result=self.fixture[request["call"]])
                print(json.dumps(reply), file=proc.stdin, flush=True)
            proc.stdin.close()
            self.assertEqual(proc.wait(timeout=15), 0, proc.stderr.read())
        self.assertEqual(len(obs.current(self.db, EVENT)), 1)
