"""Small passages cut from slices: the few table rows or sentences that answer a question.

An id names its slice and the part taken, such as t5~r3.7 (rows 3 and 7, with the header) or s12~4-6 (sentences 4 to 6), so /open
can rebuild the passage from the page alone, without knowing the question."""
import re

import rank
from textutil import clip, sentences, stem, tokens

ROOM, WHOLE, MAX_ROWS, KEEP = 650, 850, 5, 3
_NUM, _YEAR = re.compile(r"\d"), re.compile(r"\b1[5-9]\d\d\b|\b20\d\d\b")
_PLAIN = re.compile(r"^[\s$€£(]*-?[\d,.]+[\s%)]*$")
_BALANCE = re.compile(r"\bbalance sheets?\b|\bfinancial position\b", re.I)


_MONEY, _PRICE = re.compile(r"[$€£]\s?\d"), {stem(t) for t in "price pricing cost charge fee billing paid monthly minimum".split()}
_SIZE = re.compile(r"\b\d[\d,.]*\s?(?:[KMGT]i?B|ms|seconds?|minutes?|hours?|vCPUs?|requests?|million)\b", re.I)
_LIMIT = {stem(t) for t in "limit limits memory cpu quota timeout size maximum concurrency".split()}
_TERMS = re.compile(r"\bfree tier\b|\bfree (?:per|requests)|\bincluded per\b|\bminimum (?:charge|of)\b|\bper additional\b", re.I)
_RULE = re.compile(r"\b(?:cannot|must|may not|shall|no (?:state|official|person|one)|is (?:not |un)?(?:constitutional|entitled|required)|we (?:hold|conclude)|there is no)\b", re.I)


def _kind(q):
    """How much more a sentence or row is worth when it holds the kind of value asked for."""
    terms, tests = set(q.terms), []
    if terms & _PRICE:
        tests += [_MONEY, _TERMS]
    if terms & _LIMIT:
        tests.append(_SIZE)
    if "version" in terms:
        tests.append(re.compile(r"\b\d+\.\d+\b"))
    if q.wants_date:
        tests.append(_YEAR)
    return lambda text: 1.3 if any(t.search(text) for t in tests) else 1.0


def units(content):
    """Sentences and lines in order, each with the number of the line it came from."""
    out = []
    for n, line in enumerate(content.split("\n")):
        for s in ([line] if line.startswith(("```", "    ", "- ")) and len(line) < 500 else sentences(line)):
            if s.strip():
                out.append((n, s))
    return out


def _join(us):
    out = ""
    for i, (n, s) in enumerate(us):
        out += ("" if not i else " " if us[i - 1][0] == n else "\n") + s
    return out


def _cells(row):
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]


def table_parts(content):
    """(text before the table, header lines, data rows)"""
    lines = content.split("\n")
    first = next((i for i, x in enumerate(lines) if x.startswith("|")), len(lines))
    rows = [x for x in lines[first:] if x.startswith("|")]
    n = 2 if len(rows) > 1 and re.fullmatch(r"[|\s:-]+", rows[1]) else 0
    return "\n".join(lines[:first]), rows[:n], rows[n:]


def _context(rows):
    """Leading rows that only name the columns, such as years under an empty header."""
    out = []
    for i, r in enumerate(rows[:4]):
        cells = [c for c in _cells(r) if c]
        if cells and any(_PLAIN.match(c) and not re.fullmatch(r"(?:19|20)\d\d", c) for c in cells[1:]):
            break
        if len(cells) > 1 and any(re.search(r"(?:19|20)\d\d", c) for c in cells):
            out.append(i)
    return out


def _pick_rows(q, s, rows, w):
    """Row numbers that name what the question asks for, best first, and how well the first one does."""
    terms, kind = set(q.terms), _kind(q)
    bags = [[tokens(c) for c in _cells(r)] for r in rows]
    have = [set(t for c in b for t in c) & terms for b in bags]
    local = rank.idf(have, q.terms)                     # a word in every row does not tell rows apart
    seq = " " + " ".join(tokens(q.text)) + " "
    def gain(i, left):
        b = bags[i]
        v = sum(local[t] * w.get(t, 1) for t in have[i] & left)
        if not v:
            return 0.0
        label = next((c for c in b if c), [])
        if label:
            fit = sum(t in terms for t in label) / len(label)
            v *= 0.45 + 0.55 * fit
            if len(label) <= 8 and f" {' '.join(label)} " in seq:
                v *= 1.7                                # the row is named word for word
        return v * kind(rows[i]) * (1 if any(_NUM.search(c) for c in rows[i].split("|")[2:]) else 0.6)
    got, left, top = [], set(terms), 0.0
    while len(got) < MAX_ROWS:
        i = max((i for i in range(len(rows)) if i not in got), key=lambda i: (gain(i, left), -i), default=None)
        v = gain(i, left) if i is not None else 0
        if v <= 0 or got and v < 0.42 * top:
            break
        top = top or v
        got.append(i)
        left -= {t for t in have[i] if local[t] >= 0.8 * max(local[x] for x in have[i])} if v else set()
    return got, top


def _table(q, s, w, v):
    head, cols, rows = table_parts(s.content)
    small = len(rows) <= 4 and len(s.content) < 900
    got = list(range(len(rows))) if small else _pick_rows(q, s, rows, w)[0]
    if not got:
        return
    tot = sum(w.get(t, 1) for t in q.terms) or 1
    shown = set(tokens(" ".join([head, s.title, *cols[:1]] + [rows[i] for i in got])))
    named = sum(w.get(t, 1) for t in shown & set(q.terms)) / tot
    seq = " " + " ".join(tokens(q.text)) + " "
    for i in got:                                       # "Total current assets" asked for by that very name
        label = next((tokens(c) for c in _cells(rows[i]) if c), [])
        if len(label) >= 2 and f" {' '.join(label)} " in seq:
            v += 0.06 * min(6, len(label))
    if _BALANCE.search(q.text):
        flat = "\n".join(rows).lower()
        if re.search(r"\| *total assets\b", flat) and re.search(r"\| *total (?:current liabilities|liabilities and)\b", flat):
            v += 0.8                                    # the statement itself, not a note about one line of it
        elif not s.title.startswith("Figures tagged"):
            v -= 0.25
    yield v + 0.75 * named, s.id if small else f"{s.id}~r{'.'.join(str(i) for i in sorted(got))}", None


def _text(q, s, w, v):
    name = set(tokens(re.sub(r" \(part \d+ of \d+\)$|^[\d.\s]+", "", s.title.split(" > ")[-1])))
    about = len(name) >= 2 and sum(t in q.terms and w.get(t, 0) > 0.5 for t in name) >= 0.6 * len(name)       # the section on just this
    if len(s.content) <= (1800 if about else WHOLE) and not s.title.startswith("Majority opinion"):
        best = max((rank.coverage(q, w, tokens(u)) for _, u in units(s.content)), default=0)
        yield v + 0.5 * (0.55 * best + 0.45 * rank.coverage(q, w, tokens(s.content))), s.id, s.content
        return
    us = units(s.content)
    bags = [tokens(u) for _, u in us]
    each = [rank.coverage(q, w, b) if len(b) > 2 else 0 for b in bags]
    kind, ruling = _kind(q), s.title.startswith("Majority opinion")
    room = 420 if ruling else ROOM                      # a ruling is quoted by the sentence
    each = [e * kind(u) for e, (_, u) in zip(each, us)]
    if ruling:                                          # the court's own rule, not one it quotes or cites
        each = [e * (1.4 if _RULE.search(u) else 1) * (0.65 if "“" in u or len(re.findall(r"\bU\. ?S\.|\d d\b", u)) > 1 else 1) for e, (_, u) in zip(each, us)]
    best = []
    for i in range(len(us)):
        if not each[i] and i:
            continue
        a = b = i
        size = len(us[i][1])
        while True:                                     # grow towards the better neighbour while it fits
            opts = [(each[j] + 0.2 * (j > b), j == b + 1, j) for j in (a - 1, b + 1) if 0 <= j < len(us) and size + len(us[j][1]) <= room]
            if not opts or b - a >= 8:
                break
            _, _, j = max(opts)
            a, b, size = min(a, j), max(b, j), size + len(us[j][1])
        c = rank.coverage(q, w, [t for x in bags[a:b + 1] for t in x])
        best.append((0.55 * each[i] + 0.45 * c, a, b))
    best.sort(key=lambda x: (-x[0], x[1]))
    if best:
        top, a, b = best[0]
        yield v + 0.5 * top, f"{s.id}~{a}-{b}", None
        for x, c, d in best[1:]:
            if (c > b or d < a) and x > 0.8 * top:
                yield v + 0.5 * x - 0.1, f"{s.id}~{c}-{d}", None
                break


def cut(s, part):
    """The content of slice `s` that `part` names, or None."""
    m = re.fullmatch(r"r(\d+(?:\.\d+)*)", part)
    if m:
        head, cols, rows = table_parts(s.content)
        want = [int(i) for i in m.group(1).split(".")]
        if max(want) >= len(rows):
            return None
        keep = sorted(set(_context(rows)) | set(want))
        return _tidy(([clip(head, 160)] if head.strip() else []), cols + [rows[i] for i in keep])
    m = re.fullmatch(r"(\d+)-(\d+)", part)
    if m:
        us = units(s.content)[int(m[1]): int(m[2]) + 1]
        return _join(us) or None
    return None


def _tidy(head, rows):
    """Drop columns that are empty in the rows shown."""
    if len(rows) > 2 and re.fullmatch(r"[|\s:-]+", rows[1]):
        grid = [_cells(r) for r in [rows[0]] + rows[2:]]
        n = max(len(g) for g in grid)
        grid = [g + [""] * (n - len(g)) for g in grid]
        cols = [c for c in range(n) if any(g[c] for g in grid[1:])]
        if cols:
            line = lambda g: "| " + " | ".join(clip(g[c], 400).replace("|", "\\|") for c in cols) + " |"
            rows = [line(grid[0]), "|" + "---|" * len(cols)] + [line(g) for g in grid[1:]]
    return "\n".join(head + rows)


def find(slices, id):
    """(slice, content) for an id made here or by the slicer."""
    base, _, part = id.partition("~")
    if "," in id:                                       # several parts read together, each under its heading
        got = [find(slices, x) for x in id.split(",")]
        if not all(got):
            return None
        out, last = [], None
        for s, text in got:
            name = s.title.split(" > ")[-1]
            name = "" if name == last or text.startswith(name) else name
            out.append((clip(name, 90) + "\n" if name else "") + text)
            last = s.title.split(" > ")[-1]
        return got[0][0], "\n\n".join(out)
    for s in slices:
        if s.id == base:
            text = cut(s, part) if part else s.content
            return (s, text) if text else None
    return None


def _together(out, slices):
    """Text passages in one piece, so the first one opened holds what the page has on the question. Tables stay apart."""
    texts = [x for x in out if x[1].kind == "section"]
    if len(texts) < 2:
        return out
    ids = ",".join(x[2] for x in texts)
    hit = find(slices, ids) if len(ids) <= 200 else None
    if not hit:
        return out
    one = (texts[0][0], texts[0][1], ids, hit[1])
    rest = [x for x in out if x[1].kind != "section"]
    return [one] + rest if out[0] is texts[0] else rest[:1] + [one] + rest[1:]


def pick(query, slices, keep=KEEP, extra=(), title=""):
    """[(score, slice, id, content)] best first: few, short and different from each other."""
    q = rank.focus(query)
    for t in extra:                                     # what this reader cares about, when the question does not say
        if t not in q.terms:
            q.terms.append(t)
    whole = [s for s in slices if not s.boiler and s.id != "top"]
    if len(whole) > 1 and all(s.kind == "section" and "," not in s.id for s in whole) and sum(len(s.content) for s in whole) < 1100:
        ids = ",".join(s.id for s in whole)             # a short page is its own best passage
        if len(ids) <= 200:
            q = rank.focus(query)
            ranked, _ = rank.score_slices(q, whole)
            return [(ranked[0][0], ranked[0][1], ids, find(slices, ids)[1])], ranked, q
    dull = set(tokens(title))
    shown = [s for s in slices if not s.id.startswith(("hidden-", "links"))]
    ranked, w = rank.score_slices(q, shown or slices, dull)
    if any(t not in dull for t in q.terms):
        q.pairs = {p for p in q.pairs if not (p[0] in dull and p[1] in dull)}
    cands = []
    place = {id(s): n / (len(slices) or 1) for n, s in enumerate(slices)}
    kind = _kind(q)
    for v, s, _ in ranked[:40]:
        if v <= 0:
            continue
        if extra:                                       # a reader's general interest: the page's main part, with actual values
            v += 0.25 * (1 - place[id(s)]) + 0.15 * (kind(s.content) > 1) + 0.2 * bool(_TERMS.search(s.content)) * (kind(s.content) > 1)
            v -= 0.3 * bool(re.search(r"\bexamples?\b", s.title, re.I))
            name = set(tokens(re.sub(r" \(part \d+ of \d+\)$", "", s.title).split(" > ")[-1]))
            v += 0.35 * bool(name and name <= set(tokens(query)))       # the section on the very product, not a sibling of it
        if s.id == "top":                               # what the page is, and when it was published
            v += 0.35 * q.wants_date - 0.1
        cands += [(x, s, i, c) for x, i, c in (_table if s.kind == "table" else _text)(q, s, w, v)]
    cands.sort(key=lambda x: -x[0])
    out, seen, room = [], [], 1500
    tot, told = sum(w.values()) or 1, set()
    pool = [(x, s, i, c or (find([s], i) or (s, ""))[1]) for x, s, i, c in cands[:24]]
    pool = [(x, s, i, c, set(tokens(c + " " + s.title))) for x, s, i, c in pool if c]
    while pool and len(out) < keep + 2 * (bool(out) and out[0][1].title.startswith("Majority opinion")):
        gain = lambda p: p[0] + 0.5 * bool(out) * sum(w.get(t, 0) for t in p[4] - told if t in q.terms) / tot      # what the others left unsaid
        best = max(pool, key=gain)
        pool.remove(best)
        x, s, i, c, bag = best
        if out and gain(best) < 0.6 * out[0][0]:
            break
        if len(bag) < 2 or any(len(bag & b) > 0.8 * min(len(bag), len(b)) for b in seen) or out and len(c) > room:
            continue
        seen.append(bag)
        told |= bag
        room -= len(c)
        out.append((x, s, i, c))
    if not out and ranked:
        s = ranked[0][1]
        us = units(s.content)
        i = s.id if len(s.content) <= WHOLE or s.kind != "section" else f"{s.id}~0-{min(3, len(us) - 1)}"
        if s.kind == "table" and len(s.content) > 900:
            i = f"{s.id}~r" + ".".join(str(n) for n in range(min(5, len(table_parts(s.content)[2]))))
        out = [(0.0, s, i, (find([s], i) or (s, s.content))[1])]
    return _together(out, slices), ranked, q
