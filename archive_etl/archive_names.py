"""IRIs for the archives' linked names: ``archive-name:<key>``.

authorities-etl (``authorities_etl/archive_names/``) matches these names to
IISG authorities, VIAF, Wikidata and AAT, and publishes the links on the
same IRIs. The key must therefore be computed exactly as it is there:

    key = <element>-<first 16 hex of SHA-1("<element>\\t<heading>")>

where the heading is the element's text, NFC-normalised, with runs of
whitespace as one space. The element and the heading are what
ArchivesSpace's EAD exporter writes for an agent or subject record, so the
key identifies the record without its (unexported) ArchivesSpace number.
``tests/test_archive_names.py`` pins the same test vectors as authorities-etl.
"""

from __future__ import annotations

import hashlib
import unicodedata

from lxml import etree
from rdflib import URIRef

from .prefixes import ARCHIVE_NAME

TAGS = frozenset({"persname", "corpname", "famname", "name", "subject", "geogname",
                  "genreform", "occupation", "function", "title"})


def normalize(heading: str) -> str:
    return " ".join(unicodedata.normalize("NFC", heading).split())


def heading_text(el: etree._Element) -> str:
    """The heading as authorities-etl reads it: all text, joined without
    separators (unlike ``ead.text_of``), then normalised."""
    return normalize("".join(el.itertext()))


def heading_key(tag: str, heading: str) -> str:
    if tag not in TAGS:
        raise ValueError(f"not an ArchivesSpace heading element: {tag}")
    digest = hashlib.sha1(f"{tag}\t{normalize(heading)}".encode("utf-8")).hexdigest()[:16]
    return f"{tag}-{digest}"


def name_iri(tag: str, heading: str) -> URIRef:
    return ARCHIVE_NAME[heading_key(tag, heading)]
