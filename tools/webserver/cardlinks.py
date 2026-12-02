"""A card is a roadmap feature (features/<slug>.html) or any other subject (topics/<slug>.html). A link that names the
wrong folder is sent to the right one, so no page can show a 404 for a card that exists. The pages should still use
UI.cardUrl (tools/site_assets/app/ui.js); this is the net under them."""
import re
from pathlib import Path

CARD_PATH = re.compile(r"^/(features|topics)/([A-Za-z0-9._-]+\.html)$")


def card_redirect(path, site):
    """The corrected path for a card link in the wrong folder, or None (the path is fine, or no such card)."""
    clean = path.split("?")[0].split("#")[0]
    m = CARD_PATH.match(clean)
    if not m:
        return None
    site = Path(site)
    if (site / m.group(1) / m.group(2)).exists():
        return None
    other = "topics" if m.group(1) == "features" else "features"
    if (site / other / m.group(2)).exists():
        return f"/{other}/{m.group(2)}" + path[len(clean):]
    return None
