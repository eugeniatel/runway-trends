"""Small, entirely synthetic observation packets for the offline gallery interface."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from runway_core.gallery import common, inputs, phase13
from runway_core.gallery.__main__ import main


def example():
    return dict(version=1, features=["edge", "band"], galleries=[dict(id="first", rows=[
        dict(number=1, source="cap1", sha256="a" * 64, lower="other", regions={"edge": ["hem"]},
             tests={"edge": "1", "band": "0"}, conflicts=["band"]),
        dict(number=2, source="cap2", sha256="b" * 64, lower="other",
             tests={"edge": "x", "band": "u"})])])


class Contract(unittest.TestCase):
    def test_named_disagreements_and_region_evidence(self):
        packet = example()
        data, index = inputs.normalize(packet)
        a, b = data["galleries"][0]["rows"]
        self.assertEqual(index["first"][0]["source"], "cap1")
        self.assertEqual(a["regions"]["edge"], ["hem"])
        self.assertEqual(common.joint(a, packet["features"]), "?")
        self.assertEqual(common.joint(a, packet["features"], disputed=False), "0")
        self.assertEqual([common.state(b, q) for q in packet["features"]], ["x", "u"])
        self.assertEqual(common.joint(b, packet["features"]), "?")
        self.assertEqual(inputs.normalize_plan({}, data)["pairs"], [])

    def test_bad_observations_and_identities(self):
        for invalid in (dict(number=True), dict(number=3), dict(sha256="b" * 64),
                        dict(sha256="!"), dict(source=""), dict(lower="  "),
                        dict(tests={"edge": "1"}), dict(tests={"edge": True, "band": "0"}),
                        dict(regions={"band": ["leg"]}), dict(regions={"edge": []}),
                        dict(conflicts=["unknown"]), dict(conflicts=["band", "band"]),
                        dict(reviewed=True)):
            raw = example()
            raw["galleries"][0]["rows"][0].update(invalid)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                inputs.normalize(raw)

    def test_bad_packet(self):
        for invalid in (dict(version=True), dict(features=["edge", "edge"]),
                        dict(features=["edge+band", "edge"]), dict(galleries=[]),
                        dict(definitions={"edge": "missing band"}), dict(approved=True)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                inputs.normalize(dict(example(), **invalid))

    def test_plan_scope_and_groups(self):
        data, _ = inputs.normalize(example())
        for plan in (dict(pairs=[["edge", "edge"]]), dict(pairs=[["edge", "hem"]]),
                     dict(pairs=[["edge", "band"]] * 2), dict(windows=[False]),
                     dict(windows=[1, 1]), dict(limit=0), dict(subset=""),
                     dict(intervals={"unknown": []}), dict(intervals={"first": [[2, 1]]}),
                     dict(intervals={"first": [[1, 3]]}), dict(families={"A": {"bad": []}}),
                     dict(families={"A": {"first": [[1, 2], [2, 1]]}}),
                     dict(families={"A": {"first": [[1, 1]]}})):
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                inputs.normalize_plan(plan, data)
        groups = {"first": [[1, 2]]}
        plan = dict(families={"A": groups, "B": groups}, intervals={"first": [[2, 2]]})
        self.assertEqual(inputs.normalize_plan(plan, data)["families"], plan["families"])

    def test_cli_rejects_duplicate_keys_nonfinite_and_unpinned_packets(self):
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "plan.json"
            for invalid in ('{"limit":4,"limit":8}', '{"limit":NaN}', '{}'):
                p.write_text(invalid, encoding="utf-8")
                with self.assertRaises(ValueError):
                    main(["analyze", "unread", str(p), "--pilot"])


class Packet(unittest.TestCase):
    """The importer must inspect the sources, not trust derived summaries."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "work/phase13/integrated.json"
        self.original = "work/phase11/group/001.jpg"
        groups = {"garments": ["a"], "surfaces": ["b"], "accessories": ["c"],
                  "styling": ["d"], "evidence": ["motion"]}
        meta = dict(version="phase13-private-draft-v1", scope={"group": {"n": 1}},
                    hashes={}, questions=groups)
        for f in ("phase11/sources.sqlite", "phase11/group/draft.json",
                  "phase12/comparison.json", "phase12/regional-lightness.json",
                  "phase12/group/deep.json"):
            meta["hashes"]["work/" + f] = self.put("work/" + f, {})
        row = dict(number=1, gallery="group", stream_index=0, capture_id="sample",
                   slot_id="slot", view_id="view", gallery_reference="one", asset_url="two",
                   lower="other", image=self.original, sha256=self.put(self.original, b"sample"),
                   tests={v[0]: "1" for v in groups.values()}, previous={}, second12={},
                   blind13={"d": "0"}, conflicts={"d": "opposite"})
        for name, (key,) in groups.items():
            f = "work/phase13/" + name + ".json"
            fields = dict(row, image="001.jpg", tests={key: "1"})
            payload = dict(metadata={"definitions": {key: "synthetic"}}, rows=[fields])
            meta["hashes"][f] = self.put(f, payload)
        self.packet = dict(metadata=meta, rows=[row], comparisons={"ignored": 99})

    def put(self, relative, obj):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        path.write_bytes(raw)
        return sha256(raw).hexdigest()

    def load(self, packet):
        pin = self.put("work/phase13/integrated.json", packet)
        return phase13.load(self.path, pin)

    def test_projection_and_pin(self):
        data, source = self.load(self.packet)
        inputs.normalize(data)
        self.assertEqual(data["features"], ["a", "b", "c", "d"])
        self.assertEqual(data["galleries"][0]["rows"][0]["conflicts"], ["d"])
        self.assertEqual(source["original_images"], 1)
        with self.assertRaises(ValueError):
            phase13.load(self.path, "0" * 64)

    def test_private_cli_joins_and_replays_without_writing(self):
        pin = self.put("work/phase13/integrated.json", self.packet)
        self.put("plan.json", dict(input_sha256=pin, pairs=[["a", "d"]]))
        args = [str(self.path), str(self.root / "plan.json")]
        draft = main(["analyze", *args, "--pilot"])
        self.assertEqual(draft["overview"], main(["overview", *args, "--pilot"])["overview"])
        self.assertEqual(draft["overview"]["galleries"]["group"]["pairs"][0]["all"]["bounds"], [0, 1])
        self.put("draft.json", draft)
        files = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        result = main(["recheck", *args, str(self.root / "draft.json"), "--pilot"])
        self.assertEqual(result["status"], "reproduced")
        self.assertEqual(files, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_changed_image_or_predecessor(self):
        for name in (self.original, "work/phase12/comparison.json", "work/phase13/styling.json"):
            with self.subTest(name=name):
                raw = (self.root / name).read_bytes()
                self.put(name, raw + b" ")
                with self.assertRaises(ValueError):
                    self.load(self.packet)
                self.put(name, raw)

    def test_bad_join_even_when_rehashed(self):
        for patch in (dict(number=2), dict(stream_index=1), dict(lower="new"),
                      dict(conflicts={}), dict(image="../other"), dict(capture_id="other"),
                      dict(tests=dict(self.packet["rows"][0]["tests"], a="0"))):
            packet = deepcopy(self.packet)
            packet["rows"][0].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.load(packet)
        self.packet["metadata"]["hashes"]["../../unexpected"] = "0" * 64
        with self.assertRaises(ValueError):
            self.load(self.packet)

    def test_original_link_even_if_bytes_match(self):
        path = self.root / self.original
        alt = path.with_suffix(".other")
        path.rename(alt)
        path.symlink_to(alt)
        with self.assertRaises(ValueError):
            self.load(self.packet)
