"""D54, D59–D61. Manufactured landmarks on an explicit synthetic timeline."""

import json
import unittest

from runway_core import geometry as g
from tests.test_phase4c_geometry import mark, scope


def sample(i, shift=0, *, phase="stance", cycle="one", edit="continuous", paired=False,
           scale=1, pan=0, width=40, **changes):
    context = dict(frame=f"f{i}", view_id=f"v{i}", source_id="film", phase=phase,
                   region="hem", side="left")
    origin_x = 100 + pan
    left = origin_x + shift * scale
    points = [[left, 300]]
    if paired:
        points.append([left + scale * width, 300])
    anchors = dict(entity_id="A", layer="wearer")
    return dict(scope=scope(**{**context, **changes}), tick=i*10, cycle=cycle, edit=edit,
                stable_reference=True, marks=dict(
                    edge=mark("panel hem", points),
                    origin=mark("wrist", [[origin_x, 100]], **anchors),
                    reference=mark("visible band", [[origin_x, 100], [origin_x+100*scale, 100]], **anchors)))


CLOCK = dict(seconds_per_tick=.01, playback_rate=1, verified=True)
TRANSITION = dict(operation="panel lifted and secured", effect="shorter front coverage",
                  alternative="temporary swing", retained="side extension", transition_seen=True,
                  held_after=True, axis="x")


def changes():
    return [sample(0), sample(1, 10, phase="stride", state_id="operation"),
            sample(2, 20, phase="stride", state_id="fastened"),
            sample(3, 20, state_id="fastened")]


class Movement(unittest.TestCase):
    def test_local_normalization_removes_pan_and_approach(self):
        samples = [sample(0, 20), sample(1, 20, pan=30, scale=2)]
        result = g.track(samples, axis="x", time_base=CLOCK)
        segment = result["segments"][0]
        self.assertEqual(segment["duration_s"], .1)
        self.assertEqual(segment["metrics"]["position"]["net"]["delta"], 0)
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))

    def test_displacement_and_changing_span_are_distinct(self):
        sequence = [sample(0, paired=True), sample(1, 10, paired=True),
                    sample(2, 10, paired=True, width=70)]
        metrics = g.track(sequence, axis="x", paired=True, time_base=CLOCK)["segments"][0]["metrics"]
        self.assertEqual(metrics["position"]["steps"][0]["per_second"], 1)
        self.assertEqual(metrics["span"]["steps"][0]["direction"], "equal_samples")
        self.assertAlmostEqual(metrics["span"]["steps"][1]["delta"], .3)
        self.assertNotIn("deformation", metrics)
        sequence[1]["marks"]["edge"]["points"].pop()
        self.assertFalse(g.track(sequence, axis="x", paired=True)["valid"])

    def test_translating_parallel_edges_do_not_create_roundoff_motion(self):
        frames = [sample(i, 10*i, paired=True, width=20) for i in range(4)]
        metrics = g.track(frames, axis="x", paired=True)["segments"][0]["metrics"]
        self.assertEqual(metrics["span"]["excursion"], 0)
        self.assertEqual(metrics["span"]["net"]["direction"], "equal_samples")
        self.assertGreater(metrics["position"]["excursion"], 0)

    def test_vertical_hem_return_and_changed_identity(self):
        frames = [sample(i) for i in range(3)]
        for s, y in zip(frames, [300, 280, 300]):
            s["marks"]["edge"]["points"][0][1] = y
            s["marks"]["origin"] = mark("local floor", [[100, 330]], entity_id="floor", layer="ground")
        data = g.track(frames, axis="y")
        metric = data["segments"][0]["metrics"]["position"]
        self.assertEqual(metric["steps"][0]["direction"], "decreasing")
        self.assertTrue(metric["exact_sample_return"])
        self.assertAlmostEqual(metric["excursion"], .2)
        frames[1]["marks"]["edge"]["edge_id"] = "newly revealed beaded edge"
        swapped = g.track(frames, axis="y")
        self.assertFalse(swapped["valid"])
        self.assertIn("changed edge or reference identity", swapped["breaks"][0]["reasons"])

    def test_crossing_hems_keep_two_identified_edges_and_offset_sign(self):
        frames = [sample(i) for i in range(3)]
        for frame, y in zip(frames, [320, 300, 280]):
            frame["marks"]["companion"] = mark("underlayer end", [[100, y]],
                                                entity_id="skirt", layer="inner")
        data = g.track(frames, axis="y", companion=True)
        self.assertEqual([f["nominal"]["offset"] for f in data["frames"]], [-.2, 0, .2])
        metrics = data["segments"][0]["metrics"]
        self.assertEqual(metrics["position"]["excursion"], 0)
        self.assertAlmostEqual(metrics["companion"]["excursion"], .4)
        self.assertEqual(metrics["offset"]["net"]["delta"], .4)
        frames[1]["marks"]["companion"]["layer"] = "different"
        self.assertFalse(g.track(frames, axis="y", companion=True)["valid"])

    def test_no_physical_timing_without_real_time_base(self):
        for clock in (None, dict(CLOCK, verified=False), dict(CLOCK, playback_rate=.5)):
            result = g.track([sample(0), sample(1, 20)], axis="x", time_base=clock)
            self.assertTrue(result["timing_limitation"])
            segment = result["segments"][0]
            self.assertIsNone(segment["duration_s"])
            step = segment["metrics"]["position"]["steps"][0]
            self.assertEqual(step["delta"], .2)
            self.assertNotIn("per_second", step)
        for clock in (dict(CLOCK, seconds_per_tick=0), dict(CLOCK, verified=1)):
            with self.assertRaises(ValueError):
                g.track([sample(0)], axis="y", time_base=clock)

    def test_refuse_cross_cut_repeat_or_unusable_landmarks(self):
        for k, v in [("edit", "cut"), ("edit", "repeat"), ("edit", "replay"), ("edit", "edited"),
                     ("edit", "gap"), ("edit", "slow_motion"),
                     ("edit", "unknown"), ("stable_reference", False)]:
            second = sample(1, 10)
            second[k] = v
            data = g.track([sample(0), second], axis="x", time_base=CLOCK)
            self.assertFalse(data["valid"])
            self.assertTrue(data["breaks"])
        for changes_ in [dict(orientation="back"), dict(mirrored=True), dict(camera_id="c2"),
                         dict(frame="f0"), dict(orientation="oblique"), dict(source_id="film-2"),
                         dict(depth_compatible=False), dict(state_id="departure")]:
            self.assertFalse(g.track([sample(0), sample(1, **changes_)], axis="x")["valid"])
        for role in ["reference", "origin", "edge"]:
            second = sample(1)
            second["marks"][role]["visibility"] = "occluded"
            self.assertFalse(g.track([sample(0), second, sample(2)], axis="x")["valid"])

    def test_resume_only_within_new_continuous_shot(self):
        sequence = [sample(0), sample(1, 10), sample(2, 200, edit="cut"), sample(3, 210)]
        data = g.track(sequence, axis="x", time_base=CLOCK)
        self.assertEqual(len(data["segments"]), 2)
        for seg in data["segments"]:
            self.assertAlmostEqual(seg["metrics"]["position"]["excursion"], .1)
            self.assertAlmostEqual(seg["duration_s"], .1)

    def test_uncertainty_in_local_reference_can_reverse_direction(self):
        second = sample(1, 21)
        second["alternatives"] = dict(wider=dict(reference=[[100, 100], [220, 100]]))
        r = g.track([sample(0, 20), second], axis="x")["segments"][0]["metrics"]["position"]
        self.assertEqual(r["net"]["direction"], "unresolved")
        self.assertEqual(r["excursion_bounds"][0], 0)
        self.assertGreater(r["excursion_bounds"][1], 0)

    def test_recurrence_needs_comparable_complete_cycles(self):
        frames = [sample(i, 30 if i % 2 else 0, cycle=str(i//2), phase=("heel", "mid")[i%2])
                  for i in range(5)]
        segment = g.track(frames, axis="x", phases=["heel", "mid"])["segments"][0]
        self.assertEqual(segment["cycles"]["complete"], ["0", "1"])
        self.assertEqual(segment["cycles"]["incomplete"], [dict(cycle="2", observed=["heel"], missing=["mid"])])
        self.assertEqual(segment["cycles"]["recurring_phase_patterns"]["position"], [["increasing"]])
        self.assertEqual(len(segment["metrics"]["position"]["matched_phase_changes"]), 3)
        once = g.track(frames[:3], axis="x", phases=["heel", "mid"])["segments"][0]
        self.assertFalse(once["cycles"]["recurring_phase_patterns"]["position"])
        frames[2]["edit"] = "cut"
        segmented = g.track(frames, axis="x", phases=["heel", "mid"])
        for run in segmented["segments"]:
            self.assertFalse(run["cycles"]["recurring_phase_patterns"]["position"])

    def test_inconsistent_identity_and_disordered_timeline_rejected(self):
        for changed in [dict(side="right"), dict(appearance_id="b"), dict(entity_id="tie"),
                        dict(layer="other"), dict(subject_id="B"), dict(event_id="F")]:
            with self.assertRaises(ValueError):
                g.track([sample(0), sample(1, **changed)], axis="x")
        with self.assertRaises(ValueError):
            g.track([sample(1), sample(1)], axis="x")
        self.assertFalse(g.track([], axis="x")["valid"])
        self.assertFalse(g.track([sample(0)], axis="x")["valid"])

    def test_reconfiguration_requires_evidenced_transition_and_held_change(self):
        result = g.reconfiguration(changes(), **TRANSITION)
        self.assertTrue(result["valid"])
        self.assertEqual(result["payload"]["reference"], "approach")
        self.assertEqual(result["payload"]["after"], "fastened")
        for key in ["transition_seen", "held_after"]:
            self.assertFalse(g.reconfiguration(changes(), **dict(TRANSITION, **{key: False}))["valid"])
        for replacement in [sample(3), sample(3, phase="turn", state_id="fastened"),
                            sample(3, edit="cut", state_id="fastened")]:
            self.assertFalse(g.reconfiguration(changes()[:3] + [replacement], **TRANSITION)["valid"])
        self.assertFalse(g.reconfiguration(changes()[:3], **TRANSITION)["valid"])
        self.assertFalse(g.reconfiguration([sample(i, i*2) for i in range(4)], **TRANSITION)["valid"])
