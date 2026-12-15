"""Private, unreviewed image measurements for individual gallery stills.

No inventory, fitted labels, model, or persistent cache. JPEG/PNG decoding
uses macOS ImageIO and CoreGraphics in memory. Binary RGB PPM also works
without those frameworks. All tests concern image coordinates only.
"""

from contextlib import ExitStack
import hashlib
import math
from pathlib import Path
import re
import sys

from ..gallery.common import state
from ..gallery.inputs import normalize


_MAX_BYTES = 64 * 1024 * 1024
_MAX_PIXELS = 40_000_000
_GRID = 160
_LIMITS = {
    "image_lightness_gap": (0.14, 0.20),
    "image_chromatic_share": (0.20, 0.30),
    "image_shared_hue": (0.04, 0.08),
    "image_edge_density": (0.08, 0.12),
}
_TESTS = {
    "image_lightness_gap": "Absolute difference of upper and lower median OKLab L.",
    "image_chromatic_share": "Fraction of center samples with OKLCH C >= 0.05.",
    "image_shared_hue": (
        "Largest, over hue windows, of the smaller upper and lower fraction of all "
        "samples with C >= 0.05 and hue in that window. Windows span [-15,+15) "
        "degrees around multiples of 15 degrees modulo 360."
    ),
    "image_edge_density": (
        "Fraction of horizontal and vertical neighbor pairs within the center "
        "with absolute OKLab L difference >= 0.10."
    ),
}


def _definition(key):
    low, high = _LIMITS[key]
    return (f"{_TESTS[key]} Use EXIF-oriented sRGB, D65 OKLab, nearest-rank medians and "
            "six-decimal scores. Sample cell centers on a proportional grid capped at 160 "
            "on its longest side without upsampling. Floor percentage bounds, end exclusive. "
            "Center spans 20-80% of grid height, upper 20-45%, lower 55-80%. "
            f"Use both 30-70% and 35-65% of width. 1 if both scores >= {high}, "
            f"0 if both <= {low}, ? otherwise. x if either reading lacks "
            "8 rows or 8 columns in a required box.")


DEFINITIONS = {k: _definition(k) for k in _TESTS}


def _size(width, height):
    if width < 1 or height < 1 or width * height > _MAX_PIXELS:
        raise ValueError("Unusable image dimensions")


def _ppm(data):
    """One 8-bit P6 image. Do not strip whitespace bytes from the raster."""
    header = re.match(rb"P6\s+(\d{1,9})\s+(\d{1,9})\s+255(?:\r\n|\s)", data)
    if not header:
        raise ValueError("Expected a simple 8-bit binary RGB PPM")
    width, height = map(int, header.groups())
    _size(width, height)
    if len(data) != header.end() + width * height * 3:
        raise ValueError("Incomplete or multiple PPM images")
    return dict(width=width, height=height, orientation=1, format="ppm",
                profile_reported=False), data[header.end():]


def _quartz(data, kind):
    """Draw the very bytes we hashed into a top-first RGBA8 sRGB buffer.

    Local bindings avoid a compiler, subprocess, temp files and path-based
    re-opening. Release every retained object, including on decoder errors.
    """
    if sys.platform != "darwin":
        raise ValueError("JPEG and PNG extraction requires macOS ImageIO")
    import ctypes as c

    ptr, size, integer = c.c_void_p, c.c_size_t, c.c_int

    class Rect(c.Structure):
        _fields_ = [(field, c.c_double) for field in ("x", "y", "width", "height")]

    def library(name):
        return c.CDLL(f"/System/Library/Frameworks/{name}.framework/{name}")

    cf, io, cg = map(library, ("CoreFoundation", "ImageIO", "CoreGraphics"))

    def bind(lib, name, result, *args):
        fn = getattr(lib, name)
        fn.argtypes, fn.restype = args, result
        return fn

    with ExitStack() as stack:
        release = bind(cf, "CFRelease", None, ptr)

        def keep(obj):
            if not obj:
                raise ValueError("ImageIO could not read a complete image")
            stack.callback(release, obj)
            return obj

        blob = keep(bind(cf, "CFDataCreate", ptr, ptr, c.c_char_p, c.c_long)(None, data, len(data)))
        source = keep(bind(io, "CGImageSourceCreateWithData", ptr, ptr, ptr)(blob, None))
        if bind(io, "CGImageSourceGetCount", size, ptr)(source) != 1:
            raise ValueError("Expected exactly one still")
        props = keep(bind(io, "CGImageSourceCopyPropertiesAtIndex", ptr, ptr, size, ptr)(
            source, 0, None))
        get = bind(cf, "CFDictionaryGetValue", ptr, ptr, ptr)
        number = bind(cf, "CFNumberGetValue", c.c_bool, ptr, integer, ptr)

        def prop(name):
            return get(props, ptr.in_dll(io, "kCGImageProperty" + name))

        def numeric(name, default=0):
            item = prop(name)
            if not item:
                return default
            value = c.c_int64()
            if not number(item, 4, c.byref(value)):  # kCFNumberSInt64Type
                raise ValueError("Invalid image metadata")
            return value.value

        width, height = numeric("PixelWidth"), numeric("PixelHeight")
        _size(width, height)
        orientation = numeric("Orientation", 1)
        if orientation not in range(1, 9):
            raise ValueError("Invalid image orientation")
        image = keep(bind(io, "CGImageSourceCreateImageAtIndex", ptr, ptr, size, ptr)(
            source, 0, None))
        if (bind(cg, "CGImageGetWidth", size, ptr)(image) != width
                or bind(cg, "CGImageGetHeight", size, ptr)(image) != height):
            raise ValueError("Conflicting image dimensions")
        space = keep(bind(cg, "CGColorSpaceCreateWithName", ptr, ptr)(
            ptr.in_dll(cg, "kCGColorSpaceSRGB")))
        raster = bytearray(width * height * 4)
        bitmap = bind(cg, "CGBitmapContextCreate", ptr, ptr, size, size, size, size, ptr, c.c_uint)
        # kCGBitmapByteOrder32Big | kCGImageAlphaPremultipliedLast.
        context = keep(bitmap((c.c_ubyte * len(raster)).from_buffer(raster),
                              width, height, 8, width * 4, space, 0x4001))
        bind(cg, "CGContextDrawImage", None, ptr, Rect, ptr)(
            context, Rect(0, 0, width, height), image)
        if bind(io, "CGImageSourceGetStatusAtIndex", integer, ptr, size)(source, 0) != 0:
            raise ValueError("Incomplete image data")
        return dict(width=width, height=height, format=kind, orientation=orientation,
                    profile_reported=bool(prop("ProfileName"))), raster


def _decode(data):
    if data.startswith(b"P6"):
        return _ppm(data)
    if data.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in data:
        kind = "jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"IEND\xae\x42\x60\x82"):
        kind = "png"
    else:
        raise ValueError("Expected a complete JPEG, PNG or simple P6 PPM still")
    try:
        return _quartz(data, kind)
    except (AttributeError, OSError) as exc:
        raise ValueError("ImageIO or CoreGraphics unavailable") from exc


# D100, sRGB transfer function followed by Ottosson's D65 OKLab matrices.
_LINEAR = tuple(t / 12.92 if t <= 0.04045 else ((t + 0.055) / 1.055) ** 2.4
                for t in (v / 255 for v in range(256)))


def _color(rgb):
    r, g, b = (_LINEAR[v] for v in rgb)
    lms_l = (0.4122214708*r + 0.5363325363*g + 0.0514459929*b) ** (1/3)
    lms_m = (0.2119034982*r + 0.6806995451*g + 0.1073969566*b) ** (1/3)
    lms_s = (0.0883024619*r + 0.2817188376*g + 0.6299787005*b) ** (1/3)
    lightness = 0.2104542553*lms_l + 0.7936177850*lms_m - 0.0040720468*lms_s
    a = 1.9779984951*lms_l - 2.4285922050*lms_m + 0.4505937099*lms_s
    b = 0.0259040371*lms_l + 0.7827717662*lms_m - 0.8086757660*lms_s
    chroma = math.hypot(a, b)
    # Adjacent pairs of 15-degree bins give overlapping circular windows.
    hue = int(math.degrees(math.atan2(b, a)) % 360 / 15) % 24 if chroma >= 0.05 else None
    return lightness, a, b, chroma, hue


def _axis(length, longest):
    count = max(1, round(length * _GRID / longest)) if longest > _GRID else length
    return [(2*i + 1) * length // (2*count) for i in range(count)]


def _sample(image, raster):
    """Map displayed grid coordinates back to the stored raster (EXIF 1-8)."""
    w, h, orientation = image["width"], image["height"], image["orientation"]
    stride = 3 if image["format"] == "ppm" else 4
    if stride == 4 and min(raster[3::4]) != 255:
        raise ValueError("A transparent image needs an explicit compositing rule")
    xs, ys = _axis(w, max(w, h)), _axis(h, max(w, h))
    # Reflect after selecting the displayed centers, including half-pixel ties.
    if orientation in (2, 3, 7, 8):
        xs = [w - 1 - x for x in xs]
    if orientation in (3, 4, 6, 7):
        ys = [h - 1 - y for y in ys]
    colors, grid = {}, []
    endpoints = black = white = 0
    for y in ys:
        line = []
        for x in xs:
            i = stride * (y*w + x)
            rgb = raster[i], raster[i+1], raster[i+2]
            endpoints += 0 in rgb or 255 in rgb
            black += max(rgb) <= 5
            white += min(rgb) >= 250
            if rgb not in colors:
                colors[rgb] = _color(rgb)
            line.append(colors[rgb])
        grid.append(line)
    if orientation >= 5:
        grid = list(zip(*grid))
    quality = dict(grid_width=len(grid[0]), grid_height=len(grid),
                   samples=len(xs) * len(ys), channel_endpoint=endpoints,
                   near_black=black, near_white=white)
    return grid, quality


def _region(grid, margin, start, end):
    width, height = len(grid[0]), len(grid)
    x0, x1 = width * margin // 100, width * (100 - margin) // 100
    y0, y1 = height * start // 100, height * end // 100
    count = (x1 - x0) * (y1 - y0)
    region = dict(box=[x0, y0, x1, y1], samples=count,
                  sufficient=x1 - x0 >= 8 and y1 - y0 >= 8)
    if not count:
        return region
    colors, hues, edges = [], [0] * 24, 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            p = grid[y][x]
            colors.append(p)
            if p[4] is not None:
                hues[p[4]] += 1
            if x != x0:
                edges += abs(p[0] - grid[y][x-1][0]) >= 0.10
            if y != y0:
                edges += abs(p[0] - grid[y-1][x][0]) >= 0.10
    pairs = 2 * count - (y1 - y0) - (x1 - x0)
    # Nearest-rank quantiles. The coordinate medians need not co-occur.
    channels = [sorted(c) for c in list(zip(*colors))[:4]]
    region.update(
        median_oklab=[round(c[(count-1)//2], 6) for c in channels[:3]],
        median_chroma=round(channels[3][(count-1)//2], 6),
        lightness_p10=round(channels[0][(count-1)//10], 6),
        lightness_p90=round(channels[0][(9*count-1)//10], 6),
        hue_bins=hues, chromatic_samples=sum(hues), edges=edges, neighbor_pairs=pairs)
    return region


def _shared_hue(upper, lower):
    def share(region, i):
        bins = region["hue_bins"]
        return (bins[i-1] + bins[i]) / region["samples"]

    scores = [min(share(upper, i), share(lower, i)) for i in range(24)]
    peak = max(scores)
    return round(peak, 6), [i*15 for i, score in enumerate(scores) if score == peak and peak > 0]


def _measure(grid, margin):
    upper = _region(grid, margin, 20, 45)
    lower = _region(grid, margin, 55, 80)
    center = _region(grid, margin, 20, 80)
    scores = dict.fromkeys(_TESTS)
    result = dict(upper=upper, lower=lower, center=center, scores=scores)
    if center["sufficient"]:
        scores["image_chromatic_share"] = round(center["chromatic_samples"] / center["samples"], 6)
        scores["image_edge_density"] = round(center["edges"] / center["neighbor_pairs"], 6)
    if upper["sufficient"] and lower["sufficient"]:
        delta = [round(lo - up, 6) for lo, up in zip(lower["median_oklab"], upper["median_oklab"])]
        result["lower_minus_upper_oklab"] = delta
        result["median_color_distance"] = round(math.hypot(*delta), 6)
        scores["image_lightness_gap"] = abs(delta[0])
        scores["image_shared_hue"], result["shared_hue_peaks_degrees"] = _shared_hue(upper, lower)
    return result


def _proposal(key, wide, narrow):
    low, high = _LIMITS[key]
    if wide is None or narrow is None:
        return "x"
    if min(wide, narrow) >= high:
        return "1"
    if max(wide, narrow) <= low:
        return "0"
    return "?"


def _inspect(data):
    image, raster = _decode(data)
    grid, quality = _sample(image, raster)
    wide, narrow = _measure(grid, 30), _measure(grid, 35)
    proposals = {key: _proposal(key, wide["scores"][key], narrow["scores"][key])
                 for key in _TESTS}
    return dict(image=image, quality=quality, wide=wide, narrow=narrow, proposals=proposals)


def _read(path):
    if not isinstance(path, (str, Path)) or not Path(path).is_absolute():
        raise ValueError("Expected an absolute local image path")
    file = Path(path)
    try:
        if file.is_symlink() or not file.is_file() or file.stat().st_size > _MAX_BYTES:
            raise ValueError("Expected a regular image file up to 64 MiB")
        with file.open("rb") as stream:
            data = stream.read(_MAX_BYTES + 1)
    except OSError:
        raise ValueError("Could not read the local image") from None
    if not 0 < len(data) <= _MAX_BYTES:
        raise ValueError("Missing or oversized image data")
    return data


def extract(paths):
    """Return measurements keyed by SHA-256. Verify and decode the same bytes."""
    if not isinstance(paths, dict) or not paths:
        raise ValueError("Expected a nonempty image path mapping")
    result = {}
    for sha, path in paths.items():
        if not isinstance(sha, str) or not re.fullmatch("[0-9a-f]{64}", sha):
            raise ValueError("Invalid image SHA-256")
        data = _read(path)
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError("Image SHA-256 mismatch")
        result[sha] = _inspect(data)
    return result


def analyze(packet, context):
    """Join independent pixel proposals in source order. Keep input disputes separate."""
    _, evidence = normalize(packet)
    paths = context.get("paths") if isinstance(context, dict) else None
    expected = {row["sha256"] for positions in evidence.values() for row in positions}
    if not isinstance(paths, dict) or set(paths) != expected:
        raise ValueError("Image paths must match the gallery image hashes exactly")
    measures = extract(paths)
    rows = []
    for gallery in packet["galleries"]:
        for row in gallery["rows"]:
            sha = row["sha256"]
            rows.append(dict(
                gallery=gallery["id"], number=row["number"], sha256=sha,
                input_states={key: state(row, key) for key in packet["features"]},
                reopened={key: row["tests"][key] for key in sorted(row.get("conflicts", []))},
                **measures[sha]))
    return dict(
        version="image-grid-v1", unit="one still at one gallery position",
        definitions=dict(DEFINITIONS), rows=rows,
        method=[
            "Stored width and height precede EXIF orientation. ImageIO draws opaque JPEG/PNG "
            "into 8-bit sRGB via CoreGraphics. Simple P6 assumes sRGB. OKLab uses D65.",
            "On the displayed frame, cap the longer grid side at 160, round the other "
            "dimension to nearest (ties to even, minimum 1), no upsampling. Each sample "
            "uses floor((index + 0.5) * source size / grid size) on each displayed axis. "
            "Grid boxes are zero-based [left, top, right, bottom), bounds floored.",
            "Quality counts on the full grid use any channel at 0 or 255 for channel_endpoint, "
            "all <= 5 for near_black and all >= 250 for near_white.",
            "Nearest-rank percentiles. Hue counts cover successive 15-degree bins from 0 "
            "for C >= 0.05. Distance is Euclidean between coordinate medians. "
            "Medians, signed differences and scores use six decimal places.",
        ],
        calibration=dict(
            status="uncalibrated draft", automatic_acceptance=False,
            sensitivity="Compare wide and narrow boxes. Scores in the gap or on different "
                        "sides stay uncertain. Insufficient grid support takes precedence.",
            next_check="Freeze settings and compare on unexposed independent images, "
                       "stratified by framing, source and resolution. Audit abstentions too."),
        limitations=[
            "Private academic exploration. No independent validation or rights determination.",
            "The boxes can include background, skin, accessories and multiple subjects. "
            "No garment, owner, physical color, identity, intent or eligibility is inferred.",
            "A continuous field can pass the shared hue test. Sampling may miss detail or "
            "alias patterns. Edges do not identify textile texture.",
            "Framing, profiles, lighting, compression and decoder versions can affect results. "
            "Endpoint counts do not establish exposure clipping.",
            "Only proposals are measured here. Input states retain unresolved observations "
            "and reopen disputes separately. A zero applies only to the defined grid test.",
        ])
