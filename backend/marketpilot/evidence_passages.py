"""Bounded excerpt builder for user-reviewed excerpts that keep line anchors.

A saved user excerpt may embed the physical page markers of a PDF excerpt
(``[PDF p.N]`` on its own line) or the block markers of a DOCX excerpt
(``[DOCX bN]`` / ``[DOCX bN rM]`` as a line prefix).  These markers are the
user's own location labels inside supplied text: they do not prove that a real
PDF/DOCX was read, that the page or block exists, or that the numbers were
verified.  This module only keeps the original lines around a match, so the
page anchor, the table heading, units and year rows travel with the numbers.

The helper is pure and bounded: it never rewrites a line, never invents a page,
year or unit, and never returns more than ``limit`` characters.
"""

from __future__ import annotations

import re

REVIEWED_PASSAGE_LIMIT = 1200
# Strict whole-line page anchor: an inline mention, page zero, a leading zero or
# a malformed number is ordinary text and never promotes the document.
_PDF_ANCHOR_RE = re.compile(r"\[PDF p\.([1-9]\d{0,4})\]")
# DOCX markers are a line prefix written by the excerpt worker; the rest of the
# line is the original paragraph or cell text.
_DOCX_ANCHOR_RE = re.compile(r"\[DOCX b([1-9]\d{0,4})(?: r([1-9]\d{0,4}))?\]")
_CONTEXT_LINES = 3
_PDF_CONTEXT_LINES = 6
# A financial label line such as ``Earnings per share:`` carries no value of its
# own; the same page's next non-empty numeric lines are the reported values.
_COLON_LABEL_RE = re.compile(r"[:：]\s*$")
_DIGIT_RE = re.compile(r"\d")
_ADJACENT_VALUE_LINES = 2


def _pdf_anchor(line: str) -> int | None:
    match = _PDF_ANCHOR_RE.fullmatch(line.strip())
    return int(match.group(1)) if match else None


def _docx_anchor(line: str):
    return _DOCX_ANCHOR_RE.match(line)


def has_reviewed_markers(text) -> bool:
    """True when the text carries at least one strict line anchor.

    Only a whole-line positive ``[PDF p.N]`` or a line-prefix ``[DOCX bN]``
    counts; an inline marker mention stays ordinary prose."""
    if not isinstance(text, str) or not text:
        return False
    for line in text.splitlines():
        if _pdf_anchor(line) is not None or _docx_anchor(line) is not None:
            return True
    return False


def _needles(terms) -> list[str]:
    if isinstance(terms, str):
        raw = [terms]
    elif isinstance(terms, (list, tuple, set, frozenset)):
        raw = list(terms)
    else:
        raise ValueError("terms must be a string or an iterable of strings")
    needles: list[str] = []
    for term in raw:
        if not isinstance(term, str):
            raise ValueError("terms must be strings")
        value = term.casefold().strip()
        if value:
            needles.append(value)
    return needles


def _matches(line: str, needles: list[str]) -> bool:
    folded = line.casefold()
    return any(needle in folded for needle in needles)


def _adjacent_value_lines(lines: list[str], content: list[int],
                          hits: list[int]) -> list[int]:
    """Same-page numeric lines right after a matched colon-ended label.

    ``content`` is the page's non-empty line indices in order, so the scan never
    leaves the page, never reaches a distant line, and skips blank lines.  It
    stops at the second value line, at another label/any line without a digit,
    or at the end of the page.  No value is ever synthesised."""
    extras: list[int] = []
    for hit in hits:
        if not _COLON_LABEL_RE.search(lines[hit].strip()):
            continue
        try:
            position = content.index(hit)
        except ValueError:
            continue
        kept = 0
        for index in content[position + 1:]:
            if (kept >= _ADJACENT_VALUE_LINES or _COLON_LABEL_RE.search(lines[index].strip())
                    or not _DIGIT_RE.search(lines[index])):
                break
            extras.append(index)
            kept += 1
    return extras


def _bounded_complete_lines(lines: list[str], ordered: list[int], limit: int) -> str:
    """Join chosen lines in original order without cutting a line in half.

    Only whole lines are added, so the bounded excerpt never ends with a
    truncated financial row and only cut lines come from the oversize-first-line
    fallback below.  A trailing PDF page anchor without any of its body is
    dropped instead of being emitted as an orphan marker."""
    kept: list[int] = []
    total = 0
    for index in ordered:
        line = lines[index]
        width = len(line) + (1 if kept else 0)
        if total + width > limit:
            break
        kept.append(index)
        total += width
    while kept and _pdf_anchor(lines[kept[-1]]) is not None:
        kept.pop()
    if kept:
        return "\n".join(lines[index] for index in kept)
    first = ordered[0]
    if _pdf_anchor(lines[first]) is not None:
        body = next((index for index in ordered if index > first
                     and _pdf_anchor(lines[index]) is None), None)
        header = lines[first] + "\n"
        if body is None or len(header) >= limit:
            return ""
        return header + lines[body][:limit - len(header)]
    return lines[first][:limit]


def _plain_passages(lines: list[str], needles: list[str], limit: int) -> str:
    """Bounded fallback for text without anchors: matching lines, then start."""
    chosen = [line for line in lines if _matches(line, needles)][:8]
    if not chosen:
        chosen = lines[:6]
    return "\n".join(chosen)[:limit]


def reviewed_document_passages(text, terms, limit: int = REVIEWED_PASSAGE_LIMIT) -> str:
    """Keep anchored PDF/DOCX context around matching lines, in original order.

    ``text`` is a saved user excerpt that carries strict line anchors.  For a
    PDF page the nearest enclosing page marker plus that page's first six
    non-empty content lines are kept with every matching line; a DOCX table
    block keeps its nearest same-format paragraph heading plus the block's first
    three lines and every matching row.  Format switches never lend a heading or
    a page to another format, unmatched blocks contribute nothing but their own
    absence, and unmatched plain lines (a user preface) keep only their own
    matching lines.  A matched colon-ended PDF label also keeps the same page's
    next one or two numeric value lines (Basic/Diluted rows), never crossing the
    page or a DOCX block.  Matched selections are packed as whole original
    lines up to ``limit``: an over-budget line is omitted rather than cut, and a
    trailing PDF page marker without body is dropped.  With no match at all the
    bounded beginning is returned (which may end mid-line).
    """
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
        raise ValueError("limit must be a positive integer")
    if not text:
        return ""
    needles = _needles(terms)
    lines = text.splitlines()
    if not needles:
        return text[:limit]

    pages: list[int | None] = [None] * len(lines)
    docx: list[tuple[int, str | None] | None] = [None] * len(lines)
    for index, line in enumerate(lines):
        page = _pdf_anchor(line)
        if page is not None:
            pages[index] = page
            continue
        match = _docx_anchor(line)
        if match:
            docx[index] = (int(match.group(1)), match.group(2))

    anchored = any(page is not None or row is not None
                   for page, row in zip(pages, docx))
    if not anchored:
        return _plain_passages(lines, needles, limit)

    # Ordered format blocks.  A block is the unit a heading or page may belong
    # to, so a PDF page never spans a DOCX block and vice versa.
    blocks: list[dict] = []
    in_block: set[int] = set()
    for index, line in enumerate(lines):
        if pages[index] is not None:
            blocks.append({"kind": "pdf", "anchor": index, "lines": [], "page": pages[index]})
            in_block.add(index)
            continue
        if docx[index] is not None:
            previous = blocks[-1] if blocks else None
            same_group = (
                previous is not None
                and previous["kind"] == "docx"
                and previous["lines"]
                and previous["lines"][-1] == index - 1
                and docx[previous["lines"][-1]][0] == docx[index][0]
            )
            if not same_group:
                blocks.append({"kind": "docx", "lines": [], "table": False})
            block = blocks[-1]
            block["lines"].append(index)
            block["table"] = block["table"] or docx[index][1] is not None
            in_block.add(index)
            continue
        previous = blocks[-1] if blocks else None
        if previous is not None and previous["kind"] == "pdf" and (
            not previous["lines"] or previous["lines"][-1] == index - 1
        ):
            previous["lines"].append(index)
            in_block.add(index)
            continue
        # Plain line outside every format block: a user preface or tail note.

    chosen: set[int] = set()
    for index, line in enumerate(lines):
        if index in in_block:
            continue
        if _matches(line, needles):
            chosen.add(index)

    for position, block in enumerate(blocks):
        if block["kind"] == "pdf":
            hits = [index for index in block["lines"] if _matches(lines[index], needles)]
            if not hits:
                continue
            chosen.add(block["anchor"])
            content = [index for index in block["lines"] if lines[index].strip()]
            chosen.update(content[:_PDF_CONTEXT_LINES])
            chosen.update(hits)
            # A matched label ending in a colon keeps the same page's next one
            # or two numeric value lines (e.g. Basic/Diluted after Earnings per
            # share:) because those rows carry no keyword of their own.
            chosen.update(_adjacent_value_lines(lines, content, hits))
            continue
        hits = [index for index in block["lines"] if _matches(lines[index], needles)]
        if not hits:
            continue
        if block["table"]:
            # A table heading may only come from the same DOCX format run: stop
            # at the first PDF block instead of borrowing a PDF page heading.
            start = position
            while start > 0 and blocks[start - 1]["kind"] != "pdf":
                start -= 1
            heading = None
            for back in range(position - 1, start - 1, -1):
                candidate = blocks[back]
                if candidate["kind"] == "docx" and not candidate["table"] and candidate["lines"]:
                    heading = candidate["lines"][-1]
                    break
            if heading is not None:
                chosen.add(heading)
            chosen.update(block["lines"][:_CONTEXT_LINES])
        chosen.update(hits)

    if not chosen:
        return text[:limit]
    return _bounded_complete_lines(lines, sorted(chosen), limit)
