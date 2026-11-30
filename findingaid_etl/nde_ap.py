"""NDE Schema.org Application Profile enrichment, applied only to the
top-level record (not to every nested component -- see the plan: components
get structural ``sdo:isPartOf`` to their parent, but dataset-registration
properties belong to the record as a whole).

Same pattern as ``archive-marc-etl``'s ``nde_ap.py``, and the same dataset:
``dataset:archive``, IISG's archives. Until 2026-11-30 this pipeline used a
separate ``dataset:findingaid``, because the MARC pipeline published
``dataset:archive`` alongside it. With that pipeline retired, this one is the
archives dataset, and reusing its IRI keeps existing links to it working.
"""

from __future__ import annotations

from rdflib import RDF, Graph, Literal, URIRef
from rdflib.namespace import XSD

from .prefixes import DATASET, SDO

DATASET_IRI = DATASET["archive"]


def _emit_dataset_description(g: Graph) -> None:
    if (DATASET_IRI, RDF.type, SDO.Dataset) in g:
        return
    g.add((DATASET_IRI, RDF.type, SDO.Dataset))
    g.add((DATASET_IRI, SDO.name, Literal("IISG Archieven", lang="nl")))
    g.add((DATASET_IRI, SDO.name, Literal("IISH Archives", lang="en")))
    g.add((DATASET_IRI, SDO.description, Literal(
        "Archiefbeschrijvingen van het Internationaal Instituut voor Sociale "
        "Geschiedenis (IISG), met hun volledige archiefinventarissen.", lang="nl",
    )))
    # TODO(IISG): sdo:license, sdo:includedInDataCatalog, sdo:accessRights --
    # same open question as archive-marc-etl/biblio-etl's dataset nodes.


def enrich(item: URIRef, record: dict, g: Graph, *, dataset_iri: URIRef = DATASET_IRI) -> None:
    datestamp = record.get("header", {}).get("datestamp")
    if datestamp:
        g.add((item, SDO.sdDatePublished, Literal(str(datestamp), datatype=XSD.dateTime)))

    g.add((item, SDO.isPartOf, dataset_iri))
    _emit_dataset_description(g)
