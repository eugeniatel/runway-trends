"""Discover the original research checks without reading the working manifest."""

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


def _fixture(root, photos):
    # Only five slots need the identifiers pinned by the casebook replay.
    # The URLs are strings for the alignment checks. No assets are retrieved.
    gallery = ("https://www.vogue.com/fashion-shows/spring-2027-ready-to-wear/"
               "maison-martin-margiela/slideshow/collection")
    looks = []
    for number in range(1, 63):
        photo = photos.get(number)
        image = (f"https://assets.vogue.com/photos/{photo}/fixture" if photo
                 else f"https://example.invalid/fixture/{number}")
        looks.append(dict(number=number, url=f"{gallery}#{number}", image=image))
    manifest = root / "data" / "margiela-ss27.json"
    manifest.parent.mkdir()
    manifest.write_text(json.dumps(dict(id="margiela-ss27", expected=62, looks=looks)),
                        encoding="utf-8")


class _ResearchSuite(unittest.TestSuite):
    """Keep the fixture and the prototypes' bare imports local to this suite."""

    def __init__(self, temp, modules, tests):
        super().__init__([tests])
        self.temp = temp
        self.modules = modules

    def run(self, result, debug=False):
        # Some original tests patch "views.Path" by its unqualified name.
        with self.temp, patch.dict(sys.modules, self.modules):
            return super().run(result, debug)


def load_tests(loader, standard_tests, pattern):
    source = Path(__file__).resolve().parents[1] / "research"
    temp = tempfile.TemporaryDirectory(prefix="runway-research-")
    try:
        root = Path(temp.name).resolve()
        research = root / "research"
        research.mkdir()
        for path in (*source.glob("*.py"), *source.glob("*.sql")):
            shutil.copyfile(path, research / path.name)

        names = {path.stem for path in research.glob("*.py")}
        required = {"metrics", "benchmark", "observations", "test_metrics",
                    "test_benchmark", "test_observations"}
        # The casebook replays are local. A partial installation must still fail.
        casebook = {"views", "pilot", "test_views", "test_pilot"}
        replay = bool(casebook & names)
        if replay:
            required.update(casebook)
        if required - names:
            raise FileNotFoundError(source / (min(required - names) + ".py"))
        with patch.object(sys, "path", [str(research), *sys.path]), patch.dict(sys.modules):
            for name in names:
                sys.modules.pop(name, None)
            if replay:
                import views
                _fixture(root, views._PILOT_PHOTOS)
            isolated = unittest.TestLoader()
            isolated.testNamePatterns = loader.testNamePatterns
            tests = isolated.discover(str(research))
            minimum = 46 if replay else 31
            if not loader.testNamePatterns and not isolated.errors and tests.countTestCases() < minimum:
                raise RuntimeError(f"Incomplete research suite (expected at least {minimum} tests)")
            modules = {name: sys.modules[name] for name in names if name in sys.modules}
        return _ResearchSuite(temp, modules, tests)
    except BaseException:
        temp.cleanup()
        raise
