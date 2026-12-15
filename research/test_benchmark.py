"""Synthetic exposure ledger and blind references. No inventory dependencies."""

from dataclasses import FrozenInstanceError, replace
from itertools import combinations
from unittest import TestCase

from benchmark import Case, Reference, freeze, margiela_positions, preflight, score


def case(name, split="blind"):
    return Case("view-" + name, name, "capture-" + name, split, "unseen", "family-" + name)


class Exposure(TestCase):
    def test_direct_full_look_links_only(self):
        gallery = ("https://www.vogue.com/fashion-shows/spring-2027-ready-to-wear/"
                   "maison-martin-margiela/slideshow/collection#")
        image = ("https://assets.vogue.com/photos/0123456789abcdef01234567/master/w_640,c_limit/"
                 "00052-maison-margiela-spring-2027-ready-to-wear-credit-gorunway.jpg")
        valid = f"[a]({gallery}1) [b]({gallery}1) [c]({gallery}62) [d]({image})"
        self.assertEqual(margiela_positions(valid), {1, 52, 62})
        invalid = [gallery + suffix for suffix in ("", "0", "63", "17a", "6?other", "13/")]
        invalid.extend([gallery.replace("collection", "details") + "14",
                        gallery.replace("maison-martin-margiela", "another") + "11",
                        gallery.replace("2027", "2026") + "11",
                        "https://other.invalid/ref=" + gallery + "12",
                        image.replace("00052-", "00052a-"),
                        image.replace("-credit-", "-details-credit-"),
                        image.replace("assets.vogue.com", "other.invalid")])
        self.assertEqual(margiela_positions(" ".join(invalid)), set())

    def test_exposure_unknown_or_previously_used(self):
        for exposure in ("unknown", "exposed"):
            preflight([replace(case("d", "development"), exposure=exposure)])
            for split in ("calibration", "blind"):
                with self.assertRaisesRegex(ValueError, "unseen"):
                    preflight([replace(case("x", split), exposure=exposure)])
        with self.assertRaises(ValueError):
            preflight([Case("view", "a", "capture", "blind")])

    def test_appearance_capture_and_family_leakage_between_every_split(self):
        for first, second in combinations(("development", "calibration", "blind"), 2):
            a, b = case("a", first), case("b", second)
            for key in ("appearance_id", "capture_id", "family_id"):
                overlap = replace(b, **{key: getattr(a, key)})
                with self.subTest(first=first, second=second, key=key):
                    with self.assertRaisesRegex(ValueError, "crosses partitions"):
                        preflight([a, overlap], unseen_designs=True)
                    if key == "family_id":
                        preflight([a, overlap], unseen_designs=False)

    def test_same_partition_crop_and_replay_are_one_blind_appearance(self):
        a = case("a")
        cases = [a, replace(a, view_id="crop"), replace(a, view_id="replay")]
        result = freeze(cases, {"a": "present"}, **TASK)
        self.assertEqual(result.predictions, (("a", "present"),))

    def test_missing_identifiers_and_family_conflicts(self):
        a = case("a")
        for rows in [[], [a, a], [replace(a, capture_id="")], [replace(a, split="test")],
                     [replace(a, family_id=None)], [replace(a, exposure="")],
                     [a, replace(a, view_id="other", family_id="different")]]:
            with self.assertRaises(ValueError):
                preflight(rows, unseen_designs=True)

    def test_whole_sequences_are_indivisible_and_complete(self):
        cases = [case("a"), case("b"), case("c", "development")]
        preflight(cases, whole_sequences={"one": ["a", "b"], "two": ["c"]})
        for frame in [{"one": ["a", "b", "c"]}, {"one": ["a", "b"]},
                      {"one": ["a", "b", "extra"], "two": ["c"]},
                      {"one": ["a", "b", "b"], "two": ["c"]}, {}]:
            with self.assertRaises(ValueError):
                preflight(cases, whole_sequences=frame)


TASK = dict(method="synthetic-v1", feature="visible feature", selection="representative")


class FrozenScoring(TestCase):
    def test_blind_sample_rolls_up_omissions_and_unverifiable_claims(self):
        cases = [case(i) for i in "abcdefgh"] + [case("dev", "development")]
        predictions = dict(a="present", b="present", c="absent", d="absent",
                           e="abstain", f="absent", g="present")
        frozen = freeze(cases, predictions, **TASK)
        predictions["b"] = "absent"
        with self.assertRaises(FrozenInstanceError):
            frozen.predictions = ()
        references = {i: Reference("present", True, 1, 0) for i in "adeh"}
        references.update({i: Reference("absent", True, 1, 0) for i in "bc"})
        references["f"] = Reference("not_observable", False, 1, 0)
        references["g"] = Reference("conflicting", False, 2, 3)
        result = score(frozen, references)
        expected = dict(eligible=8, true_positive=1, false_positive=1, true_negative=1,
                        contradicted_absences=1, missed_positives=3, unverifiable_positives=1,
                        unverifiable_absences=1, precision=1/2, recall=1/4, false_absence=1/2,
                        accuracy=1/2, evidence_coverage=6/8, inspection_completion=7/8,
                        automated_coverage=6/8, audit_minutes=9, owner_minutes=3, owner_cases=1)
        self.assertEqual({k: result[k] for k in expected}, expected)
        self.assertEqual(result["decisions"]["not_examined"], 1)
        self.assertEqual(result["decisions"]["abstain"], 1)

    def test_abstaining_does_not_earn_correctness(self):
        frozen = freeze([case("a")], {"a": "abstain"}, **TASK)
        result = score(frozen, {"a": Reference("absent", True, 1, 0)})
        for rate in ("precision", "recall", "false_absence", "accuracy"):
            self.assertIsNone(result[rate])
        self.assertEqual(result["inspection_completion"], 1)
        self.assertEqual(result["automated_coverage"], 0)

    def test_d178_equal_totals_can_hide_a_missing_closing_run(self):
        ids = [str(i) for i in range(1, 13)]
        predicted = {"2", "8", "10", "12"}
        actual = {"2", "10", "11", "12"}
        frozen = freeze([case(i) for i in ids],
                        {i: "present" if i in predicted else "absent" for i in ids}, **TASK)
        result = score(frozen, {i: Reference("present" if i in actual else "absent",
                                             True, 1, 0) for i in ids})
        self.assertEqual(result["decisions"]["present"], result["references"]["present"])
        self.assertEqual((result["false_positive"], result["contradicted_absences"]), (1, 1))
        self.assertTrue(set(ids[-3:]) <= actual)
        self.assertFalse(set(ids[-3:]) <= predicted)

    def test_no_unscoped_or_mixed_sample_and_no_missing_references(self):
        cases = [case("a"), case("cal", "calibration")]
        for predictions in ({"cal": "present"}, {"a": "maybe"}):
            with self.assertRaises(ValueError):
                freeze(cases, predictions, **TASK)
        with self.assertRaises(ValueError):
            freeze(cases, {}, **dict(TASK, selection="mixed"))
        with self.assertRaises(ValueError):
            freeze(cases[1:], {}, **TASK)
        with self.assertRaises(ValueError):
            score(freeze(cases, {}, **TASK), {})
        for args in [("absent", False, 0, 0), ("not_applicable", False, 0, 0),
                     ("present", True, -1, 1), ("present", True, 1, float("nan"))]:
            with self.assertRaises(ValueError):
                Reference(*args)
