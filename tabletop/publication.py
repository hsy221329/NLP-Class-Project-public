"""Resolve release authority without changing the book or a saved receipt."""
from __future__ import annotations

from enum import Enum
from typing import NamedTuple

from .common import ROOT, digest, read_json


# Approved errata for already issued books. A page alone never authorizes reuse.
PUBLICATION = read_json(ROOT / "tabletop" / "publication.json")


class _Replay(Enum):
    ORIGINAL = "original"


# Never a JSON field supplied by a caller or restored from a game. Only the
# offline verifier reconstructs a pre-erratum prompt, never a live reader.
ORIGINAL_REPLAY = _Replay.ORIGINAL


class Rule(NamedTuple):
    purpose: str
    source: str


def statement_scans(case):
    """A scanned host page must follow its own grant, even if a link is copied."""
    return {p["scan"] for p in case["releases"]
            if p["kind"] == "statement" and isinstance(p.get("scan"), str)}


def ordinary_page(page, host_scans):
    """Role pages and cards cannot redeclare a host release or borrow its JPEG."""
    return ("publication" not in page and page.get("kind") != "statement"
            and ("scan" not in page or (isinstance(page["scan"], str) and page["scan"] not in host_scans)))


def corrections_for(case, pinned=None):
    """Check the actual book, even when the caller has a saved edition id."""
    if not any(p["kind"] == "statement" and "publication" not in p for p in case["releases"]):
        return {}
    edition = digest(case)
    if pinned is not None and pinned != edition:
        return {}
    return PUBLICATION.get(edition, {})


def release_rule(page, corrections, *, announcement=False):
    """Return a traceable rule, or None if the source cannot be published.

    Only host.announce writes announcements. Its recap_of is an explicit
    previous-round grant in that log, never an implicit grant in a script.
    """
    kind, stage = page["kind"], page["stage"]
    if type(stage) is not int or stage < 1:
        return None
    if announcement:
        if (kind != "statement" or page["audience"] != "*" or stage < 2
                or type(page.get("recap_of")) is not int or page["recap_of"] != stage - 1
                or page.get("indexed", True) is not True
                or page.get("publication", "recap") != "recap"
                or set(page) - {"kind", "stage", "audience", "title", "text", "ref",
                                "indexed", "recap_of", "publication"}):
            return None
        return Rule("recap", "announcement")
    if kind in ("public", "clue") and "publication" not in page:
        return Rule(kind, "kind")
    if kind != "statement" or page["audience"] != "*":
        return None
    if "publication" in page:
        purpose, source = page["publication"], "declared"
    else:
        if not corrections:
            return None
        purpose, source = corrections.get(digest(page)), "erratum"
    if purpose not in ("setup", "recap", "solution", "public_statement"):
        return None
    if purpose == "recap" and stage == 1:
        return None
    return Rule(purpose, source)


def publication_for(page, corrections):
    """Host help uses the same grant as the human and agent projections."""
    grant = release_rule(page, corrections)
    return grant.purpose if grant and page["kind"] == "statement" else None
