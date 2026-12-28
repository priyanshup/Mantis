"""How an open question relates to a feature card (stdlib only).

A question carries `features`, the cards it is linked to. Where that list comes from decides how far it can be trusted
(build_map.compute_open_items):
    direct   a card lists the question in its own open gaps (`open_gaps`): the card names it, so the link is the card's.
    source   no card lists it; the list is every card that shares one of the question's source documents. One name in it
             is still only "through its sources"; two or more are "shared".
    general  no card at all.
Nothing here guesses: a shared-source link is never promoted to a direct one, and nothing is dropped or reclassified.
"""


def card_gaps(cards):
    """{question id: slug} for every question a card lists in its own open gaps."""
    return {g: c["slug"] for c in cards for g in (c.get("open_gaps") or [])}


def classify(item, gaps):
    """{"kind": direct | shared | source | general, "slug": the card that lists it (direct only), "features": every linked slug}."""
    feats = list(item.get("features") or [])
    slug = gaps.get(item["id"], "")
    if slug:
        return {"kind": "direct", "slug": slug, "features": feats or [slug]}
    if not feats:
        return {"kind": "general", "slug": "", "features": []}
    return {"kind": "shared" if len(feats) > 1 else "source", "slug": "", "features": feats}


def direct_for(slug, items, gaps):
    """The questions a card itself lists, in the order given. A question that only reaches the card through a shared source is not here."""
    return [o for o in items if gaps.get(o["id"]) == slug]


def tiers(slug, qs, own_ids):
    """(listed, sole, shared) for a card's questions. listed: the card names it in its own open gaps. sole: not listed, but no other
    feature shares its sources. shared: reaches the card only through a source other features also use. Counts only; nothing is moved."""
    listed = [o for o in qs if o["id"] in own_ids]
    sole = [o for o in qs if o not in listed and (o.get("features") or []) == [slug]]
    return listed, sole, [o for o in qs if o not in listed and o not in sole]
