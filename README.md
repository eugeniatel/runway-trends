# Runway inventory

A Python + SQLite workspace for asking multiple questions about the same collection. Requires Python 3.9 or later. Run commands from this folder. No package installation is needed for cataloging, manual review or reporting.

## Start with Maison Margiela SS27

    python3 runway.py init
    python3 runway.py hints
    python3 runway.py queue
    python3 runway.py claims

The included manifest covers the numbered 62-look mainline show on September 29, 2026. Each look has an original gallery link, a direct photo reference, and normalized suggestions derived from Vogue’s image descriptions. Images are credited to Isidore Montag / Gorunway.com. The manifest includes the house's collection statement as an attributed paraphrase. The database stays on your device. Running init again preserves annotations.

The metadata baseline counts a category at most once per look. Coat includes overcoat, jacket includes blazer, trousers includes jeans and dress includes gown. A publisher can apply both coat and jacket to the same garment. An omitted tag is unknown. Use hints to prioritize a review, and reviewed item records to answer questions about the clothes.

## Review a look

    python3 runway.py checkout 1 --out look-01.json --open

This opens the reference image gallery and writes an editable JSON file. List every distinguishable visible garment, accessory and pair of shoes under items. Assign one category per physical item. Keep the same item in one row even when it appears in two photos. Place the more specific name in subtype. Example of the item format:

    {"family":"garment","category":"coat","subtype":"trench coat",
     "evidence":"Belted outer layer covering the torso and extending below the hips.",
     "attributes":{"color":"beige","layer":"outer"}}

Record a doubtful item with category unknown and explain the uncertainty in evidence. Record an occluded area in the look note. Do not infer exact fibers from appearance. For comparable results, use lowercase English attributes such as color, pattern, length and layer with consistent values. Each attribute holds a single text value in this version; use primary color for color. Use identical names across houses and seasons. Current family/category vocabulary is in runway.py under CATEGORIES. Store a source-specific observation in evidence if needed. For a data entry pass, the unrestricted subtype and attributes let you add detail without changing the database schema.

    python3 runway.py review look-01.json --by Eugenia
    python3 runway.py report frequency
    python3 runway.py report pairs
    python3 runway.py report attributes --attribute color --family garment

Only submit a review after checking the whole visible outfit. Checkout starts from the most recent human inventory, falling back to the latest model draft, or an empty list. Review creates a new revision. To revise, check out to a fresh filename. The JSON records the version you started with; stale submissions are rejected. Empty inventories require an explanation. Undo a mistaken submission by checking out the current revision and submitting a correction. Earlier revisions remain in SQLite.

## Model-assisted entry

If you already run Ollama locally with an image-capable model, start its local service and run:

    ollama pull gemma3:4b
    python3 runway.py suggest 1
    python3 runway.py checkout 1 --out look-01-draft.json --open

The command fetches the referenced image and sends it to localhost. To use an image you already have, pass --image PATH. The output is a proposed item list with attributes and visible clues. It is stored in a separate draft revision. Run report frequency --stage draft to explore the model's output. Compared with manual labels, measure missed categories as well as incorrect suggestions before allowing any automatic acceptance. Human review is explicit in this version.

## Ask other questions

Frequency counts distinct looks containing a category. Multiple items of the same category count once per look. Pairings count distinct looks where both categories appear. Attribute reports count distinct looks by category and attribute value, including missing values. Share uses the number of inventoried looks at the selected stage. Every report includes coverage and the contributing look numbers. Zero coverage gives an empty result. Attribute counts can overlap if one look contains multiple items of a category with different values.

By default results cover garments. Use --family footwear, accessory or all for other scopes. Groupings and new questions can also be written as SQL against looks, items, current_inventory and claims. A new question about an unrecorded feature requires an additional annotation pass for that feature. Reviewed material and model suggestions remain independent. Unknown and other categories are excluded from frequency and pair rankings.

## Add a collection

Import another manifest shaped like data/margiela-ss27.json. For a compatible public Vogue ready-to-wear gallery, copy data/margiela-source.json, change the source fields, enter the official expected count and the gallery URL, then run:

    python3 collect_vogue.py new-source.json new-show.json
    python3 runway.py init new-show.json
    python3 runway.py --show NEW_SHOW_ID queue
    python3 runway.py report frequency --compare NEW_SHOW_ID

The collector also accepts --html saved-gallery.html. It reads numbered runway image filenames, skips detail views, deduplicates sizes, and refuses to write an incomplete sequence. Other publishers or filename conventions can use a separate collector producing the same manifest. Do not mix diffusion lines with mainline seasons. For an individual house or garment claim, set scope to collection, look:NUMBER, or another explicit identifier in the claim record.

Sources: [Maison Margiela show notes](https://www.maisonmargiela.com/en-us/mm-brand-show-ss27.html) and [Vogue Runway, 62 numbered looks](https://www.vogue.com/fashion-shows/spring-2027-ready-to-wear/maison-martin-margiela/slideshow/collection).
