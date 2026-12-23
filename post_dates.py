"""Decide whether an item is newly published or an old one that was edited.

Every item keeps:
  d  the date shown in the dashboard
  e  1 if d is only a "last edited" date (shown as UPDATED, not NEW)
  p  publish date, stored when it is known and differs from d
"""
from datetime import date, timedelta

UNDATED = '2000-01-01'   # the dashboard shows this as "-"
EDIT_GAP = 3             # days between publishing and lastmod that do not count as an edit
FRESH = 14               # a URL seen for the first time counts as new if its lastmod is this recent
BULK = 25                # more unseen URLs than this in one run means a site change, not new posts

def shift(d, days):
    return (date.fromisoformat(d) + timedelta(days=days)).isoformat()

def settle(old, pub, lastmod, seen_before, today):
    """old: previous record or None. pub: RSS date. lastmod: sitemap date.
    seen_before: False when the site is new to the tracker or added URLs in bulk."""
    if lastmod and lastmod > today: lastmod = today
    if pub and pub > today: pub = today
    if not pub and old:
        pub = old.get('p') or (old['d'] if old.get('d') and not old.get('e') and old['d'] != UNDATED else None)
    elif not pub and seen_before and (not lastmod or lastmod >= shift(today, -FRESH)):
        pub = lastmod or today
    if pub and (not lastmod or lastmod <= shift(pub, EDIT_GAP)): return {'d': pub}
    if pub: return {'d': lastmod, 'e': 1, 'p': pub}
    if lastmod: return {'d': lastmod, 'e': 1}
    if old and old.get('d'): return {k: old[k] for k in ('d', 'e', 'p') if old.get(k)}
    return {'d': UNDATED}
