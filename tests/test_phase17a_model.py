"""Synthetic, in-memory checks of the model boundary. No optional packages."""

import hashlib
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, patch

from runway_core.recognition import model


_MODEL = b"synthetic model"
_IMAGE = b"synthetic still"
_PATH = Path(__file__)  # Regular file for stat checks. Reads are replaced in memory.


def digest(data):
    return hashlib.sha256(data).hexdigest()


def stream(data):
    return patch.object(Path, "open", return_value=io.BytesIO(data))


class VerificationTests(unittest.TestCase):
    def test_model_pin_checked_before_runtime_import_or_session(self):
        with patch.object(model, "_runtime") as runtime, stream(_MODEL):
            with self.assertRaisesRegex(ValueError, "model SHA-256 mismatch"):
                model.Segmenter(_PATH)
            runtime.assert_not_called()

    def test_missing_package_fails_only_on_request(self):
        with patch.dict(sys.modules, {"numpy": None}):
            with self.assertRaisesRegex(ValueError, "NumPy"):
                model._runtime()

    def test_bad_local_inputs(self):
        for path in (None, 13, {}, _PATH.parent, "", "https://invalid.invalid/a"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                model.Segmenter(path)
        with patch.object(Path, "is_symlink", return_value=True), patch.object(Path, "open") as opened:
            with self.assertRaises(ValueError):
                model.Segmenter(_PATH)
            opened.assert_not_called()

    def test_empty_and_growing_files_are_rejected(self):
        for data in (b"", b"12345"):
            with self.subTest(data=data), stream(data), patch.object(Path, "stat") as stat:
                stat.return_value = SimpleNamespace(st_size=1, st_mode=0o100644)
                with self.assertRaisesRegex(ValueError, "Empty or oversized"):
                    model._verified_bytes(_PATH, digest(data), "image", 4)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.np = Mock(__version__="np-test")
        self.ort = Mock(__version__="ort-test")
        self.image = Mock(__version__="image-test")
        self.ops = Mock()
        self.runtime = self.np, self.ort, self.image, Mock(), self.ops
        self.session = self.ort.InferenceSession.return_value
        self.session.get_providers.return_value = ["CPUExecutionProvider"]

    def segmenter(self):
        with patch.object(model, "_MODEL_SHA256", digest(_MODEL)), stream(_MODEL) as opened:
            with patch.object(model, "_runtime", return_value=self.runtime):
                segmenter = model.Segmenter(_PATH)
        opened.assert_called_once_with("rb")
        return segmenter

    def test_only_verified_bytes_reach_cpu_and_metadata_is_portable(self):
        segmenter = self.segmenter()
        options = self.ort.SessionOptions.return_value
        self.ort.InferenceSession.assert_called_once_with(
            _MODEL, sess_options=options, providers=["CPUExecutionProvider"])
        self.session.disable_fallback.assert_called_once_with()
        self.assertTrue(options.use_deterministic_compute)
        self.assertEqual(options.execution_mode, self.ort.ExecutionMode.ORT_SEQUENTIAL)
        meta = segmenter.metadata
        self.assertEqual(meta["sha256"], digest(_MODEL))
        self.assertEqual(meta["settings"]["intra_op_threads"], options.intra_op_num_threads)
        self.assertEqual(meta["settings"]["inter_op_threads"], 1)
        self.assertEqual(meta["settings"]["size"], [512, 512])
        self.assertEqual(len(meta["settings"]["class_groups_by_id"]), 18)
        self.assertEqual(meta["runtime"]["onnxruntime"], "ort-test")
        encoded = json.dumps(meta, allow_nan=False)
        self.assertNotIn(str(_PATH), encoded)
        self.assertEqual(meta, json.loads(encoded))
        meta["settings"]["mean"][0] = 99
        self.assertEqual(segmenter.metadata["settings"]["mean"], [0.485, 0.456, 0.406])

    def test_unexpected_provider_fails_closed(self):
        self.session.get_providers.return_value = ["another", "CPUExecutionProvider"]
        with self.assertRaises(ValueError):
            self.segmenter()

    def test_changed_or_malformed_image_hash_blocks_decode(self):
        segmenter = self.segmenter()
        for sha in (None, 123, "", "z"*64, digest(_IMAGE) + "\n", digest(b"other")):
            with self.subTest(sha=sha), stream(_IMAGE), self.assertRaises(ValueError):
                segmenter.predict(_PATH, sha)
        self.image.open.assert_not_called()
        self.session.run.assert_not_called()

    def test_decoder_failure_is_a_value_error(self):
        segmenter = self.segmenter()
        self.image.open.side_effect = OSError("unrecognized image")
        with stream(_IMAGE), self.assertRaises(ValueError):
            segmenter.predict(_PATH, digest(_IMAGE))
        self.session.run.assert_not_called()

    def test_native_non_square_frame_keeps_background_and_exif_dimensions(self):
        segmenter = self.segmenter()
        source = Mock(spec=["width", "height", "load", "getexif"], width=16, height=24)
        source.getexif.return_value = {274: 6}
        self.image.open.return_value = MagicMock()
        self.image.open.return_value.__enter__.return_value = source
        upright = self.ops.exif_transpose.return_value
        upright.getbands.return_value = ("R", "G", "B")
        upright.info = {}
        rgb = upright.convert.return_value
        rgb.width, rgb.height = 24, 16
        pixels = [[[v, 0, 0] for v in range(x, x+3)] for x in (1, 4)]
        self.np.asarray.return_value.tolist.return_value = pixels
        logits = SimpleNamespace(shape=(1, 18, 2, 3))
        self.session.run.return_value = [logits]
        labels = [[0, 4, 1], [17, 8, 9]]
        confidence = [[0.9, 0.7, 0.6], [0.8, 0.4, 0.7]]
        with patch.object(model, "_input_tensor", return_value="tensor") as tensor:
            with patch.object(model, "_grid", return_value=(labels, confidence)) as grid:
                with stream(_IMAGE) as opened:
                    frame = segmenter.predict(str(_PATH), digest(_IMAGE))
        opened.assert_called_once_with("rb")
        self.assertEqual(self.image.open.call_args.args[0].getvalue(), _IMAGE)
        self.ops.exif_transpose.assert_called_once_with(source)
        bilinear = self.image.Resampling.BILINEAR
        tensor.assert_called_once_with(rgb, bilinear, self.np)
        self.session.run.assert_called_once_with(["logits"], {"pixel_values": "tensor"})
        grid.assert_called_once_with(logits, self.np)
        rgb.resize.assert_called_once_with((3, 2), bilinear)
        self.assertEqual(frame, dict(width=3, height=2, source_width=24, source_height=16,
                                     labels=labels, confidence=confidence, rgb=pixels))
        self.assertEqual(frame, json.loads(json.dumps(frame, allow_nan=False)))
        with stream(b"changed"), self.assertRaises(ValueError):
            segmenter.predict(_PATH, digest(_IMAGE))
        self.assertEqual(self.session.run.call_count, 1)

    def test_bad_logits_rejected_before_class_selection(self):
        self.np.ndarray = SimpleNamespace
        self.np.isfinite.return_value.all.return_value = False
        for shape in ((18, 2, 3), (2, 18, 1, 3), (1, 17, 2, 3), (1, 18, 0, 3), (1, 18, 2, 3)):
            with self.subTest(shape=shape), self.assertRaises(ValueError):
                model._grid(SimpleNamespace(ndim=len(shape), shape=shape, dtype=self.np.float32), self.np)
        self.np.isfinite.assert_called_once()
