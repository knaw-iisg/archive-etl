"""Origination (creator) and controlled-access (subject) name entities.
Ported from ead2rico's ``sdo/xsl/names.xsl``: each name element becomes a
resource typed by its EAD element, with its heading as ``sdo:name "…"@und``.

The resource is ``archive-name:<key>`` (see ``archive_names.py``): the EAD
element plus the exact heading, which is how ArchivesSpace's exporter writes
an agent or subject record. The same name in several archives is therefore
one resource, and authorities-etl publishes its links (IISG authority, VIAF,
Wikidata, AAT, with PROV-O provenance) on the same IRI. The heading is tagged
``und`` as authorities-etl tags it, so the merged graph has one name, not two.
"""

from __future__ import annotations

from rdflib import RDF, Graph, Literal, URIRef

from .archive_names import heading_text, name_iri
from .ead import direct_children
from .prefixes import SDO

_ABOUT_TYPES = {
    "corpname": SDO.Organization,
    "famname": SDO.Organization,
    "genreform": SDO.Thing,
    "geogname": SDO.Place,
    "name": SDO.Thing,
    "persname": SDO.Thing,
    "subject": SDO.Thing,
}
# persname under controlaccess is a named individual, not a generic Thing.
_ABOUT_TYPES["persname"] = SDO.Person

_CREATOR_TYPES = {
    "persname": SDO.Person,
    "corpname": SDO.Organization,
    "famname": SDO.Organization,
}


def add_creator(g: Graph, subject: URIRef, origination_el) -> None:
    """``<origination>`` (with a nested persname/corpname/famname) -> sdo:creator."""
    for tag, cls in _CREATOR_TYPES.items():
        for name_el in direct_children(origination_el, tag):
            name = heading_text(name_el)
            if not name:
                continue
            node = name_iri(tag, name)
            g.add((subject, SDO.creator, node))
            g.add((node, RDF.type, cls))
            g.add((node, SDO.name, Literal(name, lang="und")))


def add_subjects(g: Graph, subject: URIRef, controlaccess_el) -> None:
    """``<controlaccess>`` -> one ``sdo:about`` name resource per name/subject
    child (skipping the ``<head>`` label child)."""
    for tag, cls in _ABOUT_TYPES.items():
        for name_el in direct_children(controlaccess_el, tag):
            name = heading_text(name_el)
            if not name:
                continue
            node = name_iri(tag, name)
            g.add((subject, SDO.about, node))
            g.add((node, RDF.type, cls))
            g.add((node, SDO.name, Literal(name, lang="und")))
