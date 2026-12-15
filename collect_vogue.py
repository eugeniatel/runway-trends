"""Build a legacy reference manifest from permitted, already saved Vogue HTML.

Offline only. A complete numbered set verifies publisher slots, never the number
of appearances, their identity, the runway order or rights to the media.
"""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unicodedata
from urllib.parse import unquote, urlsplit

TAGS = {"coat":"coat|overcoat", "jacket":"jacket|blazer", "trousers":"pants|jeans",
        "dress":"dress|gown", "skirt":"skirt", "vest":"vest", "shirt":"blouse|shirt",
        "shorts":"shorts", "bag":"bag|handbag", "necklace":"necklace", "scarf":"scarf", "cape":"cape"}

_GALLERY = re.compile(
    r"/fashion-shows/(spring|fall|pre-fall)-([0-9]{4})(-ready-to-wear)?/"
    r"([a-z0-9-]+)/slideshow/collection/?")
_FILENAME = re.compile(
    r"([0-9]{5})-([a-z0-9-]+?)-((?:spring|fall|pre-fall)-[0-9]{4})"
    r"(-ready-to-wear)?-credit-([a-z0-9-]+)\.jpe?g", re.I)
_HOUSES = {"maison-martin-margiela": "maison-margiela"}
_SEASONS = {"spring": ("spring", "spring-summer", "ss"),
            "fall": ("fall", "autumn-winter", "fall-winter", "aw", "fw"),
            "pre-fall": ("pre-fall", "prefall", "pf")}
_PUBLISHER = ("www.vogue.com", "vogue.com")


def _slug(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Missing show metadata")
    text = unicodedata.normalize("NFKD", value.casefold()).encode("ascii", "ignore")
    return re.sub("[^a-z0-9]+", "-", text.decode()).strip("-")


def _same_page(url, gallery):
    """A canonical may point to the show overview instead of its slideshow."""
    page = urlsplit(url)
    path = urlsplit(gallery).path.rstrip("/")
    return (page.scheme == "https" and page.netloc.lower() in _PUBLISHER
            and page.path.rstrip("/") in (path, path.removesuffix("/slideshow/collection")))


def _gallery_identity(show, gallery):
    if not isinstance(show, dict) or not isinstance(gallery, str):
        raise ValueError("Expected show metadata and a collection URL")
    parts = urlsplit(gallery)
    match = _GALLERY.fullmatch(parts.path)
    if (parts.scheme != "https" or parts.netloc.lower() not in _PUBLISHER
            or not match or (match[1] != "pre-fall" and not match[3])):
        raise ValueError("Expected a Vogue ready-to-wear collection gallery")
    source = show.get("source")
    if isinstance(source, str):
        page = urlsplit(source)
        if (page.netloc.lower() in _PUBLISHER and page.path.startswith("/fashion-shows/")
                and not _same_page(source, gallery)):
            raise ValueError("Vogue source disagrees with gallery")
    season, year, _, house = match.groups()
    valid_seasons = {prefix.replace("-", "") + suffix
                     for prefix in _SEASONS[season] for suffix in (year, year[-2:])}
    if _slug(show.get("season")).replace("-", "") not in valid_seasons:
        raise ValueError("Show season disagrees with gallery")
    line = _slug(show.get("line"))
    if not re.fullmatch(r"(?:mainline-)?(?:womenswear-|women-s-|womens-)?(?:ready-to-wear|rtw)", line):
        raise ValueError("Expected a compatible ready-to-wear line")
    house = _HOUSES.get(house, house)
    supplied = _slug(show.get("house"))
    if _HOUSES.get(supplied, supplied) != house:
        raise ValueError("Show house disagrees with gallery")
    return house, f"{season}-{year}"


def _parse_image(url):
    if not isinstance(url, str):
        raise ValueError("Missing Vogue asset reference")
    parts = urlsplit(url)
    name = unquote(parts.path.rsplit("/", 1)[-1])
    match = _FILENAME.fullmatch(name)
    if (parts.scheme != "https" or parts.netloc.lower() != "assets.vogue.com"
            or not match or (not match[4] and not match[3].lower().startswith("pre-fall-"))):
        raise ValueError("Unsupported Vogue collection image")
    number = int(match[1])
    if number == 0:
        raise ValueError("Publisher positions start at 1")
    # Width and crop parameters can vary across copies of a single photo.
    photo = re.match(r"/photos/([^/]+)/", parts.path)
    asset_id = "photo:" + unquote(photo[1]) if photo else "filename:" + name
    house = match[2].lower()
    return number, name, asset_id, (_HOUSES.get(house, house), match[3].lower())


def _signature(name):
    return name[6:].rsplit(".", 1)[0].lower()


def validate_reference(show, gallery, image, number):
    """Return (filename signature, asset ID) for one compatible publisher slot."""
    identity = _gallery_identity(show, gallery)
    position, name, asset_id, image_identity = _parse_image(image)
    if type(number) is not int or position != number or identity != image_identity:
        raise ValueError(f"Vogue filename disagrees with event or position {number}")
    return _signature(name), asset_id


class _Batch:
    """One filename family (including credit), one asset per publisher slot."""

    def __init__(self):
        self.signature = None
        self.positions = {}
        self.assets = {}

    def add(self, position, signature, asset):
        if self.signature is not None and signature != self.signature:
            raise ValueError("Mixed Vogue event or credit filenames")
        self.signature = signature
        if self.positions.setdefault(position, asset) != asset:
            raise ValueError(f"Conflicting assets at position {position}")
        if self.assets.setdefault(asset, position) != position:
            raise ValueError("A Vogue photo ID occurs at multiple positions")


def validate_manifest(show):
    """Check a partial or complete legacy manifest. Return its base gallery URL."""
    looks = show.get("looks") if isinstance(show, dict) else None
    if not isinstance(looks, list) or not looks:
        raise ValueError("Expected a nonempty list of publisher slots")
    gallery = show.get("gallery")
    if gallery is not None:
        if not isinstance(gallery, str):
            raise ValueError("Invalid gallery URL")
        gallery = gallery.partition("#")[0]
    batch = _Batch()
    for item in looks:
        if not isinstance(item, dict) or not isinstance(item.get("url"), str):
            raise ValueError("Invalid publisher slot")
        position = item.get("number")
        if gallery is None:
            gallery = item["url"].partition("#")[0]
        if item["url"] != f"{gallery}#{position}":
            raise ValueError("Mismatched publisher locator")
        signature, asset = validate_reference(show, gallery, item.get("image"), position)
        batch.add(position, signature, asset)
    return gallery


class Gallery(HTMLParser):
    def __init__(self):
        super().__init__()
        self.looks = {}
        self._batch = _Batch()
        self.canonicals = []

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag == "link" and "canonical" in (data.get("rel") or "").lower().split():
            self.canonicals.append(data.get("href") or "")
        if tag != "img":
            return
        position = None
        for key, url in attrs:
            if key not in ("src", "data-src") or not url:
                continue
            parts = urlsplit(url)
            name = unquote(parts.path.rsplit("/", 1)[-1])
            # Ignore page decoration and the separately numbered detail gallery.
            if (not re.match(r"^[0-9]{5}-.+-credit-.+\.jpe?g$", name, re.I)
                    or re.search(r"-details?-credit-", name, re.I)):
                continue
            number, name, asset, _ = _parse_image(url)
            if position is not None and position != number:
                raise ValueError("Conflicting src and data-src positions")
            position = number
            self._batch.add(number, _signature(name), asset)
            label = data.get("alt") or ""
            tags = {cat for cat, words in TAGS.items() if re.search(r"\b(?:" + words + r")\b", label, re.I)}
            if number in self.looks:
                old_name, _, old_tags = self.looks[number]
                if name != old_name:
                    raise ValueError(f"Conflicting filenames at position {number}")
                tags |= old_tags
            self.looks[number] = (name, url, tags)


def build_manifest(metadata, html):
    """Convert saved references only. Do all checks before creating output."""
    if not isinstance(metadata, dict) or not isinstance(metadata.get("gallery"), str):
        raise ValueError("Missing gallery metadata")
    show = metadata.copy()
    gallery = show.pop("gallery").partition("#")[0]
    _gallery_identity(show, gallery)
    count = show.get("expected")
    if type(count) is not int or not 1 <= count <= 99999:
        raise ValueError("Expected a positive publisher count up to 99999")
    parser = Gallery()
    parser.feed(html)
    parser.close()
    for canonical in parser.canonicals:
        if not _same_page(canonical, gallery):
            raise ValueError("Saved page canonical URL disagrees with gallery")
    expected = set(range(1, count + 1))
    found = set(parser.looks)
    if found != expected:
        raise ValueError(f"Incomplete or mixed gallery. Missing: {sorted(expected-found)}. Extra: {sorted(found-expected)}")
    show["looks"] = [dict(number=n, url=f"{gallery}#{n}", image=parser.looks[n][1],
                          metadata_tags=sorted(parser.looks[n][2])) for n in sorted(found)]
    validate_manifest(show)
    return show


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("metadata", help="JSON with show fields, expected count, claims and gallery URL")
    p.add_argument("output")
    p.add_argument("--html", required=True, help="Already saved collection HTML permitted for this use")
    args = p.parse_args()
    try:
        metadata = json.loads(Path(args.metadata).read_text(encoding="utf-8"))
        show = build_manifest(metadata, Path(args.html).read_text(encoding="utf-8"))
        with open(args.output, "x", encoding="utf-8") as file:
            file.write(json.dumps(show, indent=2, ensure_ascii=False) + "\n")
    except (OSError, ValueError) as exc:
        p.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
