"""archive-name IRIs: the same keys as authorities-etl, and one resource per name."""

from __future__ import annotations

import unicodedata

import pytest
from lxml import etree
from rdflib import Graph, Literal, URIRef
from rdflib.namespace import Namespace

from archive_etl.archive_names import heading_key, heading_text
from archive_etl.component import map_component

SDO = Namespace("https://schema.org/")
AN = "https://iisg.amsterdam/id/archive-name/"
_NSMAP = 'xmlns:ead="urn:isbn:1-931666-22-9"'


# Must match authorities-etl's tests/test_archive_names.py::test_key_vectors.
@pytest.mark.parametrize("tag,heading,key", [
    ("persname", "Marx, Karl", "persname-5c07f0690b03395b"),
    ("geogname", "Netherlands", "geogname-0d67d00ae80c7f62"),
    ("subject", "Strikes/Labour conflicts", "subject-c320925060dd471e"),
    ("persname", "Hašek, Jaroslav", "persname-90c44e35cea439b0"),
])
def test_key_vectors(tag, heading, key):
    assert heading_key(tag, heading) == key


def test_heading_text_is_normalised_but_otherwise_exact():
    el = etree.fromstring(f"<ead:persname {_NSMAP}> Ha{unicodedata.normalize('NFD', 'š')}ek,\n  Jaroslav "
                          "</ead:persname>")
    assert heading_text(el) == "Hašek, Jaroslav"
    split = etree.fromstring(f"<ead:corpname {_NSMAP}>Partij<ead:emph>X</ead:emph></ead:corpname>")
    assert heading_text(split) == "PartijX"  # joined as authorities-etl joins it


def _map(item: str, fragment: str) -> tuple[Graph, URIRef]:
    g, subject = Graph(), URIRef(f"https://iisg.amsterdam/id/collection/{item}")
    map_component(g, subject, etree.fromstring(f"<ead:archdesc {_NSMAP}>{fragment}</ead:archdesc>"))
    return g, subject


def test_names_are_archive_name_iris_shared_across_archives():
    fragment = ("<ead:did><ead:origination><ead:persname>Marx, Karl</ead:persname></ead:origination></ead:did>"
                "<ead:controlaccess><ead:geogname>Netherlands</ead:geogname></ead:controlaccess>")
    g1, a = _map("TEST1", fragment)
    g2, b = _map("TEST2", fragment)
    marx = URIRef(AN + "persname-5c07f0690b03395b")
    assert (a, SDO.creator, marx) in g1 and (b, SDO.creator, marx) in g2
    assert (marx, SDO.name, Literal("Marx, Karl", lang="und")) in g1
    assert (a, SDO.about, URIRef(AN + "geogname-0d67d00ae80c7f62")) in g1
