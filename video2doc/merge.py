"""Merge scroll-overlap while preserving original document reading order."""
from difflib import SequenceMatcher
import unicodedata
import re


def norm(text):
    return re.sub(r"\W+", "", unicodedata.normalize("NFKC", text).casefold())


def equivalent(a, b):
    if a.kind in {"image", "video"} or b.kind in {"image", "video"}:
        if a.kind != b.kind or not a.fingerprint or not b.fingerprint:
            return False
        distance = (int(a.fingerprint, 16) ^ int(b.fingerprint, 16)).bit_count()
        return distance <= 12
    if a.kind != b.kind:
        return False
    x, y = norm(a.text), norm(b.text)
    return bool(x and y and (x == y or (min(len(x), len(y)) >= 20 and SequenceMatcher(None, x, y, autojunk=False).ratio() >= .93)))


def merge_blocks(existing, incoming, window=40):
    if not existing or not incoming:
        return list(existing) + list(incoming)
    # Best contiguous match anywhere in recent history. Prevents repeated
    # header/footer-only matches from globally removing intentional repeats.
    start = max(0, len(existing) - window)
    best = None
    for i in range(start, len(existing)):
        for j in range(len(incoming)):
            n = 0
            while i+n < len(existing) and j+n < len(incoming) and equivalent(existing[i+n], incoming[j+n]):
                n += 1
            if not n:
                continue
            # Stronger matches first, then prefer the most recent position.
            candidate = (n, i, -j)
            if best is None or candidate > best:
                best = candidate
    if best is None:
        return list(existing) + list(incoming)
    n, i, negative_j = best
    j = -negative_j
    # Frame is entirely inside already observed document: no new material.
    if j == 0 and j+n == len(incoming):
        return list(existing)
    # Scrolling forward: only append material following the overlapping tail.
    if i+n == len(existing):
        return list(existing) + list(incoming[j+n:])
    # An internal overlap may be backward scrolling; retain existing order.
    if j+n < len(incoming):
        k = j+n
        z = i+n
        while k < len(incoming) and z < len(existing) and equivalent(existing[z], incoming[k]):
            z += 1
            k += 1
        if z == len(existing):
            return list(existing) + list(incoming[k:])
    return list(existing) + list(incoming)
