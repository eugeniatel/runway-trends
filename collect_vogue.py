"""Build an importable collection manifest from the public Vogue slideshow HTML."""
import argparse
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

TAGS = {"coat":"coat|overcoat", "jacket":"jacket|blazer", "trousers":"pants|jeans",
        "dress":"dress|gown", "skirt":"skirt", "vest":"vest", "shirt":"blouse|shirt",
        "shorts":"shorts", "bag":"bag|handbag", "necklace":"necklace", "scarf":"scarf", "cape":"cape"}


class Gallery(HTMLParser):
    def __init__(self):
        super().__init__()
        self.looks = {}

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        data = dict(attrs)
        for key in ("src", "data-src"):
            url = data.get(key) or ""
            parts = urlsplit(url)
            name = unquote(parts.path).rsplit("/", 1)[-1]
            match = re.match(r"^(\d{5})-.*ready-to-wear-credit-.*\.jpe?g$",name,re.I)
            if not match or parts.hostname != "assets.vogue.com":
                continue
            number = int(match[1])
            label = data.get("alt") or ""
            tags = {cat for cat,words in TAGS.items() if re.search(r"\b(?:"+words+r")\b",label,re.I)}
            if number in self.looks:
                old_name, _, old_tags = self.looks[number]
                if name != old_name:
                    raise ValueError(f"Conflicting filenames for look {number}")
                tags |= old_tags
            self.looks[number] = (name,url,tags)
            break


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("metadata",help="JSON with show fields, expected count, claims and gallery URL")
    p.add_argument("output")
    p.add_argument("--html",help="Previously saved public collection HTML")
    args = p.parse_args()
    show = json.loads(Path(args.metadata).read_text())
    gallery = show.pop("gallery").split("#")[0]
    if args.html:
        html = Path(args.html).read_text()
    else:
        with urlopen(Request(gallery,headers={"User-Agent":"RunwayInventory/1.0"}),timeout=30) as response:
            html = response.read().decode("utf-8")
    parser = Gallery()
    parser.feed(html)
    expected = set(range(1,show["expected"]+1))
    found = set(parser.looks)
    if found != expected:
        p.exit(1,f"Incomplete or mixed gallery. Missing: {sorted(expected-found)}. Extra: {sorted(found-expected)}. No output written.\n")
    show["looks"] = [dict(number=n,url=f"{gallery}#{n}",image=parser.looks[n][1],metadata_tags=sorted(parser.looks[n][2])) for n in sorted(found)]
    with open(args.output,"x") as file:
        file.write(json.dumps(show,indent=2,ensure_ascii=False)+"\n")


if __name__ == "__main__":
    main()
