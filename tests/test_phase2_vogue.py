"""Synthetic publisher slots only. No galleries, media, or inventory stores."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from collect_vogue import Gallery, build_manifest, validate_manifest, validate_reference


GALLERY = "https://www.vogue.com/fashion-shows/spring-2027-ready-to-wear/test-house/slideshow/collection"
SHOW = dict(id="fixture", house="Test House", line="Mainline ready-to-wear",
            season="SS27", shown="2026-10-03", expected=2, source="https://example.org",
            credit="Test Photographer / Studio", claims=[], gallery=GALLERY)


def image(n):
    return (f"https://assets.vogue.com/photos/id{n}/master/w_640,c_limit/"
            f"{n:05d}-test-house-spring-2027-ready-to-wear-credit-studio.jpg")


def tag(url, alt=""):
    return f'<img alt="{alt}" src="{url}">'


def row(n):
    return dict(number=n, url=f"{GALLERY}#{n}", image=image(n))


class OfflineGallery(unittest.TestCase):
    def test_legacy_output_and_size_variants(self):
        small = image(1).replace("640", "320")
        detail = image(2).replace("-credit-", "-details-credit-")
        saved = (f'<link rel="canonical" href="{GALLERY}">' + tag(image(2), "handbag")
                 + tag(detail, "scarf") + tag(small, "blazer") + '<img src="placeholder">'
                 + f'<img data-src="{image(1)}" alt="Pants, blazer">')
        manifest = build_manifest(dict(SHOW, gallery=GALLERY + "#2"), saved)
        expected = {k: v for k, v in SHOW.items() if k != "gallery"}
        expected["looks"] = [dict(row(1), metadata_tags=["jacket", "trousers"]),
                             dict(row(2), metadata_tags=["bag"])]
        self.assertEqual(manifest, expected)
        self.assertEqual(validate_manifest(manifest), GALLERY)
        self.assertEqual(validate_reference(SHOW, GALLERY, small, 1),
                         validate_reference(SHOW, GALLERY, image(1), 1))

    def test_complete_mixed_sequences_fail_independently_of_metadata(self):
        for suspect in (image(2).replace("-house-", "-other-"),
                        image(2).replace("2027", "2026"),
                        image(2).replace("spring", "fall"),
                        image(2).replace("studio", "another"),
                        image(2).replace("ready-to-wear", "couture"),
                        image(2).replace("id2", "id1")):
            with self.subTest(suspect=suspect), self.assertRaises(ValueError):
                Gallery().feed(tag(image(1)) + tag(suspect))
            with self.assertRaises(ValueError):
                validate_manifest(dict(SHOW, looks=[row(1), dict(row(2), image=suspect)]))

    def test_conflicting_attributes_same_number_and_photo_ids(self):
        for extra in (image(1).replace("id1", "other"), image(2),
                      image(1).replace("studio", "another"), image(1).replace("https:", "http:")):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                Gallery().feed(f'<img src="{image(1)}" data-src="{extra}">')
        with self.assertRaises(ValueError):
            Gallery().feed(tag(image(1)) + tag(image(1).replace("id1", "duplicate")))
        parser = Gallery()
        parser.feed(f'<img src="{image(1)}" data-src="{image(1).replace("640", "1280")}">')
        self.assertEqual(set(parser.looks), {1})

    def test_consistent_wrong_show_and_invalid_source_metadata(self):
        saved = tag(image(1)) + tag(image(2))
        for override in (dict(house="Other House"), dict(line="Menswear"),
                         dict(line="Diffusion ready-to-wear"), dict(season="SS26"),
                         dict(gallery=GALLERY.replace("test-house", "another")),
                         dict(gallery=GALLERY.replace("collection", "details")),
                         dict(gallery=GALLERY.replace("www.", "fake.")),
                         dict(expected=True), dict(expected=0), dict(expected=1),
                         dict(expected=3), dict(expected="2")):
            with self.subTest(override=override), self.assertRaises(ValueError):
                build_manifest(dict(SHOW, **override), saved)
        with self.assertRaises(ValueError):
            build_manifest(SHOW, saved.replace("test-house", "another"))
        with self.assertRaises(ValueError):
            build_manifest(SHOW, '<link rel="canonical" href="https://other.invalid">' + saved)

    def test_legacy_partial_manifest_and_invalid_locators(self):
        self.assertEqual(validate_manifest(dict(SHOW, looks=[row(2)])), GALLERY)
        for bad in (dict(row(1), number=True), dict(row(1), url=GALLERY + "#2"),
                    dict(row(1), image=image(2)), dict(row(1), image=None),
                    dict(row(1), image=image(1).replace("assets.", "proxy.")),
                    dict(row(1), image=image(1).replace("00001", "00001a")),
                    dict(row(1), url=GALLERY.replace("test-house", "other") + "#1")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_manifest(dict(SHOW, looks=[bad]))

    def test_show_overview_must_refer_to_the_same_event(self):
        overview = GALLERY.removesuffix("/slideshow/collection")
        saved = f'<link rel="canonical" href="{overview}/">' + tag(image(1)) + tag(image(2))
        show = build_manifest(dict(SHOW, source=overview), saved)
        self.assertEqual(validate_manifest(show), GALLERY)
        with self.assertRaises(ValueError):
            validate_manifest(dict(show, source=overview.replace("spring", "fall")))
        with self.assertRaises(ValueError):
            build_manifest(SHOW, saved.replace(overview, overview + "/slideshow/details"))

    def test_alias_and_alternate_season_conventions(self):
        legacy = GALLERY.replace("test-house", "maison-martin-margiela")
        asset = image(1).replace("test-house", "maison-margiela")
        validate_reference(dict(SHOW, house="Maison Margiela"), legacy, asset, 1)
        for season, token in (("FW2027", "fall-2027-ready-to-wear"), ("Pre-Fall 2027", "pre-fall-2027")):
            gallery = GALLERY.replace("spring-2027-ready-to-wear", token)
            asset = image(1).replace("spring-2027-ready-to-wear", token)
            validate_reference(dict(SHOW, season=season), gallery, asset, 1)

    def test_cli_requires_saved_html_and_never_overwrites(self):
        script = Path(__file__).resolve().parents[1] / "collect_vogue.py"
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "metadata.json").write_text(json.dumps(SHOW))
            output = root / "manifest.json"
            html = root / "saved.html"

            def run(*args):
                return subprocess.run([sys.executable, "-B", str(script), "metadata.json", output, *args],
                                      cwd=root, text=True, capture_output=True, timeout=5)

            self.assertIn("--html", run().stderr)
            html.write_text(tag(image(1)) + tag(image(2).replace("test-house", "other")))
            self.assertNotEqual(run("--html", html).returncode, 0)
            self.assertFalse(output.exists())
            html.write_text(tag(image(1)) + tag(image(2)))
            result = run("--html", html)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(output.read_text()), build_manifest(SHOW, html.read_text()))
            output.write_text("sentinel")
            self.assertNotEqual(run("--html", html).returncode, 0)
            self.assertEqual(output.read_text(), "sentinel")


class EvidenceAdapter(unittest.TestCase):
    def test_reference_only_and_incremental_mixed_families(self):
        import sqlite3
        from runway_core import evidence
        from runway_core.db import migrate
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        migrate(db)
        packet = evidence.legacy_packet(dict(SHOW, looks=[dict(row(1), visual_draft="ignore",
                                                               metadata_tags=["dress"])]))
        evidence.intake(db, packet)
        self.assertNotIn("visual_draft", str(packet))
        self.assertNotIn("metadata_tags", str(packet))
        self.assertFalse(db.execute("SELECT 1 FROM evidence_current_matches").fetchall())
        second = evidence.legacy_packet(dict(SHOW, looks=[row(2)]))
        for bad in (image(2).replace("studio", "other"), image(2).replace("id2", "id1")):
            with self.assertRaises(evidence.Quarantined):
                evidence.intake(db, dict(second, slots=[dict(second["slots"][0], asset_url=bad)]))
        self.assertEqual(len(evidence.records(db, "fixture")), 1)
        evidence.intake(db, second)
        report = evidence.coverage(db, "fixture")
        self.assertEqual(report["by_source"]["vogue-collection"]["unrepresented_numbers"], 0)
        self.assertEqual(report["collection"]["dispositions"], {"unmatched": 2})
        self.assertIsNone(report["collection"]["verified_total"])
