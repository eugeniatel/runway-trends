"""Offline, unreviewed semantic segmentation of one hash-pinned still.

The model sees the entire frame. Each cell gets one model class, including
background. It supplies no person, object, layer or appearance assignments.
"""

from copy import deepcopy
import hashlib
from io import BytesIO
from pathlib import Path
import re
import sys


_MODEL_SHA256 = "12aee5578c95cd43706062d9a37e7359b320c147c92c437681c730a580716ef4"
_SIZE = (512, 512)
_MEAN = (0.485, 0.456, 0.406)
_STD = (0.229, 0.224, 0.225)
_THREADS = 4
_MAX_PIXELS = 40_000_000
# Retain both channels for each paired category without inferring sides.
_GROUPS = (
    "background", "hat", "hair", "sunglasses", "upper-clothes", "skirt",
    "pants", "dress", "belt", "shoe", "shoe", "face", "leg", "leg",
    "arm", "arm", "bag", "scarf",
)


def _verified_bytes(path, expected, kind, limit):
    """Hash and consume the same bytes, even if the file changes later."""
    if not isinstance(expected, str) or not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError(f"Invalid {kind} SHA-256")
    try:
        file = Path(path)
        if file.is_symlink() or not file.is_file() or file.stat().st_size > limit:
            raise ValueError(f"Expected a regular local {kind} file within size limits")
        with file.open("rb") as stream:
            data = stream.read(limit + 1)
    except (OSError, TypeError) as exc:
        raise ValueError(f"Could not read local {kind}") from exc
    if not 0 < len(data) <= limit:
        raise ValueError(f"Empty or oversized {kind}")
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected:
        raise ValueError(f"{kind} SHA-256 mismatch")
    return data, actual


def _runtime():
    try:
        import numpy as np
        import onnxruntime as ort
        from PIL import Image, ImageCms, ImageOps
    except ImportError as exc:
        raise ValueError("Local segmentation requires NumPy, Pillow with ImageCms and ONNX Runtime") from exc
    return np, ort, Image, ImageCms, ImageOps


def _decode(data, image, cms, ops):
    """Return an opaque, EXIF-upright sRGB image independent of the stream."""
    with image.open(BytesIO(data), formats=("JPEG", "PNG")) as source:
        if (getattr(source, "n_frames", 1) != 1
                or not 0 < source.width * source.height <= _MAX_PIXELS):
            raise ValueError("Expected one still of at most 40 million pixels")
        source.load()
        if source.getexif().get(274, 1) not in range(1, 9):
            raise ValueError("Invalid EXIF orientation")
        upright = ops.exif_transpose(source)
        if "A" in upright.getbands() or "transparency" in upright.info:
            if upright.convert("RGBA").getchannel("A").getextrema()[0] < 255:
                raise ValueError("Transparent still requires an explicit compositing rule")
        profile = upright.info.get("icc_profile")
        if profile:
            if upright.mode == "P":
                upright = upright.convert("RGB")
            return cms.profileToProfile(upright, BytesIO(profile), cms.createProfile("sRGB"),
                                        outputMode="RGB")
        return upright.convert("RGB")


def _input_tensor(rgb, bilinear, np):
    pixels = np.asarray(rgb.resize(_SIZE, bilinear), dtype=np.float32) / 255.0
    normalized = (pixels - np.asarray(_MEAN, dtype=np.float32)) / np.asarray(_STD, dtype=np.float32)
    return np.ascontiguousarray(normalized.transpose(2, 0, 1)[None, ...])


def _grid(logits, np):
    """Reduce all classes on the native output grid. Ties favor the lower ID."""
    if (not isinstance(logits, np.ndarray) or logits.ndim != 4
            or logits.shape[:2] != (1, len(_GROUPS)) or min(logits.shape[2:]) < 1
            or logits.dtype != np.float32 or not np.isfinite(logits).all()):
        raise ValueError("Expected finite float32 logits with shape [1, 18, height, width]")
    scores = logits[0].astype(np.float64)
    labels = scores.argmax(axis=0)
    # The maximum class has numerator exp(0) after shifting. This also
    # avoids constructing or interpolating full-resolution probabilities.
    with np.errstate(under="ignore"):
        confidence = 1.0 / np.exp(scores - scores.max(axis=0)).sum(axis=0)
    return labels.tolist(), confidence.tolist()


class Segmenter:
    """Reuse a CPU session for local images. Neither images nor results are cached."""

    def __init__(self, model_path):
        model, digest = _verified_bytes(model_path, _MODEL_SHA256, "model", 128 * 1024**2)
        self._np, ort, self._image, self._cms, self._ops = _runtime()
        options = ort.SessionOptions()
        options.intra_op_num_threads = _THREADS
        options.inter_op_num_threads = 1
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.use_deterministic_compute = True
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        provider = "CPUExecutionProvider"
        try:
            self._session = ort.InferenceSession(model, sess_options=options, providers=[provider])
            if self._session.get_providers() != [provider]:
                raise ValueError("Expected CPU-only execution")
            self._session.disable_fallback()
        except Exception as exc:
            raise ValueError("Could not initialize the pinned CPU model") from exc
        self._metadata = {
            "source": "Xenova/segformer_b2_clothes",
            "revision": "cb6ac44e641faa309f29561c1afe08d87ef52631",
            "file": "onnx/model.onnx",
            "sha256": digest,
            "runtime": {
                "python": ".".join(map(str, sys.version_info[:3])),
                "numpy": self._np.__version__, "pillow": self._image.__version__,
                "onnxruntime": ort.__version__,
            },
            "settings": {
                "provider": provider, "execution": "sequential", "deterministic_compute": True,
                "intra_op_threads": _THREADS, "inter_op_threads": 1,
                "input": "EXIF-upright sRGB, bilinear resize, float32 NCHW",
                "size": list(_SIZE), "divisor": 255, "mean": list(_MEAN), "std": list(_STD),
                "labels": "Native logits argmax, lowest class ID on ties",
                "class_groups_by_id": list(_GROUPS),
                "confidence": "Maximum softmax across all 18 classes, float64 reduction",
                "rgb": "Upright sRGB resized bilinearly to the native logits grid",
            },
            "limitations": [
                "Unreviewed model suggestions. Scores are uncalibrated and missed cues remain possible.",
                "Whole-frame classes can mix people, layers and objects. No instance identity.",
                "Square resizing changes proportions. Small or hidden details may be lost.",
                "Single opaque JPEG or PNG up to 64 MiB and 40 million pixels. Untagged RGB assumes sRGB.",
            ],
        }

    @property
    def metadata(self):
        return deepcopy(self._metadata)

    def predict(self, path, sha256):
        """Return one top-left-origin, row-major frame using only verified image bytes."""
        data, _ = _verified_bytes(path, sha256, "image", 64 * 1024**2)
        try:
            rgb = _decode(data, self._image, self._cms, self._ops)
            bilinear = self._image.Resampling.BILINEAR
            tensor = _input_tensor(rgb, bilinear, self._np)
            logits, = self._session.run(["logits"], {"pixel_values": tensor})
            labels, confidence = _grid(logits, self._np)
            height, width = logits.shape[2:]
            colors = self._np.asarray(rgb.resize((width, height), bilinear)).tolist()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("Could not decode or segment the verified still") from exc
        return {
            "width": width, "height": height,
            "source_width": rgb.width, "source_height": rgb.height,
            "labels": labels, "confidence": confidence, "rgb": colors,
        }
