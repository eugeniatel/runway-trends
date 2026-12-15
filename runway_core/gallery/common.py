"""Same-position visibility rules shared by the offline gallery analyses (D38, D44)."""


def state(row, feature, *, disputed=True):
    """Preserve the original state unless we reopen a documented disagreement."""
    code = row["tests"][feature]
    return "?" if disputed and feature in row.get("conflicts", ()) else code


def locations(row, feature):
    """A whole view or an unspecified location cannot prove regional agreement."""
    labels = row.get("regions", {}).get(feature, [])
    if not isinstance(labels, list) or any(not isinstance(s, str) or not s.strip() for s in labels):
        raise ValueError("Expected a list of supported locations")
    return set(labels) - {"whole", "unspecified"}


def joint(row, features, *, disputed=True):
    """Count a conjunction once. A visible negative rules it out for this view."""
    codes = {state(row, feature, disputed=disputed) for feature in features}
    if not codes:
        raise ValueError("A conjunction needs at least one feature")
    if "0" in codes:
        return "0"
    return "1" if codes == {"1"} else "?"
