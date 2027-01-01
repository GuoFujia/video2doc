"""Align overlapping OCR blocks without globally deleting repeated content."""
from dataclasses import replace
from difflib import SequenceMatcher
import unicodedata
import re


def norm(text):
    return re.sub(r'\W+', '', unicodedata.normalize('NFKC', text).casefold())


def equivalent(a, b):
    if a.kind in {'image', 'video'} or b.kind in {'image', 'video'}:
        return (a.kind == b.kind and bool(a.fingerprint and b.fingerprint)
                and (int(a.fingerprint,16) ^ int(b.fingerprint,16)).bit_count() <= 12)
    if a.kind != b.kind and {a.kind, b.kind} != {'list', 'paragraph'}:
        return False
    x, y = norm(a.text), norm(b.text)
    if not x or not y:
        return False
    if x == y:
        return True
    # Clipped paragraphs only match when a substantial boundary is shared.
    if min(len(x),len(y)) >= 12 and (x in y or y in x):
        return True
    if min(len(x), len(y)) >= 12 and 1.2 * min(len(x), len(y)) < max(len(x), len(y)):
        size = min(len(x), len(y))
        # OCR may disagree on one character at a clipped boundary.
        if max(SequenceMatcher(None, x[:size], y[:size], autojunk=False).ratio(),
               SequenceMatcher(None, x[-size:], y[-size:], autojunk=False).ratio()) >= .85:
            return True
    return min(len(x),len(y)) >= 20 and SequenceMatcher(None,x,y,autojunk=False).ratio() >= .90


def atomize(blocks):
    result = []
    for b in blocks:
        if b.kind == 'list':
            for line in b.text.splitlines():
                if not line.strip():
                    continue
                line = re.sub(r'^\s*[•●·]\s*', '- ', line)
                if re.match(r'^\s*(?:[-*+]\s|\d+[.)]\s)', line) or not result or result[-1].kind != 'list':
                    result.append(replace(b, text=line))
                else:
                    result[-1] = replace(result[-1], text=result[-1].text + '\n' + line)
        elif b.kind == 'paragraph' and '\n' in b.text:
            result.extend(replace(b, text=line.strip()) for line in b.text.splitlines() if line.strip())
        else:
            result.append(b)
    return result


def merge_blocks(existing, incoming, window=80):
    existing, incoming = atomize(existing), atomize(incoming)
    if not existing or not incoming:
        return existing + incoming
    offset = max(0, len(existing)-window)
    tail = existing[offset:]
    # Match a clipped figure through its immediately preceding paragraph.
    if len(tail) >= 2 and tail[-1].kind in {'image','video'}:
        for j in range(min(3, len(incoming)-1)):
            if equivalent(tail[-2], incoming[j]) and incoming[j+1].kind == tail[-1].kind:
                current, prior = incoming[j+1], tail[-1]
                area = lambda b: (b.bbox[2]-b.bbox[0])*(b.bbox[3]-b.bbox[1])
                preferred = current if area(current) > area(prior) else prior
                existing[-1] = tail[-1] = preferred
                incoming[j+1] = preferred
                break
    anchors = [j for j,b in enumerate(incoming) if equivalent(tail[-1], b)]
    forced = (len(tail)-1, anchors[-1]) if anchors else None
    # Longest monotone alignment tolerates OCR block grouping and clipped edges.
    n, m = forced if forced else (len(tail), len(incoming))
    dp = [[0]*(m+1) for _ in range(n+1)]
    for i in range(n-1,-1,-1):
        for j in range(m-1,-1,-1):
            dp[i][j] = max(dp[i+1][j],dp[i][j+1],
                           1+dp[i+1][j+1] if equivalent(tail[i],incoming[j]) else 0)
    pairs = []
    i = j = 0
    while i < n and j < m:
        if dp[i+1][j] == dp[i][j]:
            i += 1
        elif equivalent(tail[i],incoming[j]) and dp[i][j] == 1+dp[i+1][j+1]:
            pairs.append((offset+i,j)); i += 1; j += 1
        elif dp[i+1][j] >= dp[i][j+1]:
            i += 1
        else:
            j += 1
    if forced:
        pairs.append((offset+forced[0],forced[1]))
    if not pairs:
        return existing + incoming
    # One short heading in the middle is insufficient evidence of overlap.
    if len(pairs) == 1 and pairs[0][0] != len(existing)-1 and len(norm(incoming[pairs[0][1]].text)) < 20:
        if len(incoming) == 1:
            return existing
        return existing + incoming
    # A figure at the same position after a matching paragraph may be clipped
    # differently. Keep the larger capture; no caption-based global deduplication.
    old, new = pairs[-1]
    if old == len(existing)-2 and new+1 < len(incoming) and existing[-1].kind in {'image','video'} and incoming[new+1].kind == existing[-1].kind:
        prior, current = existing[-1], incoming[new+1]
        area = lambda b: (b.bbox[2]-b.bbox[0])*(b.bbox[3]-b.bbox[1])
        if area(current) > area(prior):
            existing[-1] = current
        pairs.append((len(existing)-1,new+1))
    if pairs[-1][0] < len(existing)-1:
        return existing
    for old, new in pairs:
        if len(norm(incoming[new].text)) > len(norm(existing[old].text)):
            existing[old] = replace(incoming[new], level=existing[old].level)
    # Fill previously clipped gaps between anchors, e.g. a heading that was
    # invisible in the preceding frame. Preserve existing unmatched material.
    result = []
    prev_old = prev_new = -1
    for old, new in pairs:
        gap = existing[prev_old+1:old]
        if prev_old >= 0 and not gap:
            gap = incoming[prev_new+1:new]
        result.extend(gap)
        result.append(existing[old])
        prev_old, prev_new = old, new
    return result + incoming[prev_new+1:]


def stabilize_headings(blocks):
    """Reuse the first observed numbering style's level across screenshots."""
    levels = {}
    for b in blocks:
        if b.kind != 'heading':
            continue
        text = b.text.lstrip('# ')
        category = None
        for name, pattern in [('letter',r'^[A-Z][.、．]'), ('chinese',r'^[一二三四五六七八九十]+[、．.]'), ('number',r'^\d+[.、．]'), ('bracket',r'^[（(][一二三四五六七八九十\d]+[）)]')]:
            if re.match(pattern,text):
                category = name
                break
        if category:
            b.level = levels.setdefault(category, b.level)
    return blocks
