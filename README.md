# archive-etl

IISG's archives pipeline. Maps the OAI-PMH-harvested EAD 2002 finding aids
(archival inventories) of IISG's archives to RDF: each archive's
collection-level description plus the full nested hierarchy of
series/subseries/files/items below it, every level interlinked via
`sdo:isPartOf`.

> **Formerly `findingaid-etl`.** Renamed on 2026-11-30 because it is *the*
> archives pipeline: it describes the archives themselves; the finding aid is
> only its source format. The Python package is still `findingaid_etl`, and
> the named graph is still `https://iisg.amsterdam/graph/findingaid`. The
> earlier MARC-based archives pipeline, which held this name before, is now
> [archive-marc-etl](https://github.com/knaw-iisg/archive-marc-etl) (retired).
> The collection-level `collection:<id>` IRIs are unchanged from that pipeline.

Property mapping decisions are ported from
[ivozandhuis/ead2rico](https://github.com/ivozandhuis/ead2rico)'s
schema.org-flavored XSLT (`sdo/xsl/*.xsl`), reimplemented here in Python +
lxml + rdflib, preferring archive-marc-etl's existing `iisgv:` predicates over
ead2rico's schema.org-only choices where a direct analog already exists
(e.g. `iisgv:arrangement` instead of a generic `sdo:description`).

## Public instance

This pipeline's output is merged with six others into a single public
knowledge graph, browsable at **https://kb.zijdeman.nl** and queryable
directly at **https://sparql.zijdeman.nl** (or via QLever's own query UI
at **https://kg.zijdeman.nl**) -- see
[iisg-kb-viewer](https://github.com/knaw-iisg/iisg-kb-viewer) and
[triplestore](https://github.com/knaw-iisg/triplestore).

## Structure

```
collection:ARCH00018        # top-level record, from <archdesc>
collection:ARCH00018#1      # first-level component, sdo:isPartOf the above
collection:ARCH00018#1-1    # nested under #1
collection:ARCH00018#1-1-1  # ...and so on, however deep the EAD goes
```

Every `<c>`/`<c01>`-`<c12>` becomes its own `sdo:ArchiveComponent`. Verified
against real IISG records up to 4 levels deep and 933 components in a single
finding aid (`ARCH00031`), processed in well under a second.

**`sdo:name`/`sdo:description` are not language-tagged** -- same reasoning as
archive-marc-etl: EAD's `langmaterial` describes the archived materials'
languages, not the finding-aid text's own language.

**Covers what archive-marc-etl's MARC adds at collection level**, so archive-marc-etl
can be retired: the top-level record is also typed `rico:RecordSet`, gets
`iisgv:nativeViewer` from `<eadid>` (the handle URL), and `<processinfo>` /
`<altformavail>` / `<accessrestrict>` map to `iisgv:actionNote` /
`iisgv:physicalNote` / `iisgv:access` + `iisgv:accessRestriction`, as MARC
583 / 530 / 506 did. Note labels in `<head>` ("Access", "Raadpleging", ...)
are left out of the values. Not carried over: MARC's raw `marc:` control
fields and the constant `iisgv:location`.

**Known simplification:** text is extracted as plain strings (markup like
inline `<emph>`/`<num>` is dropped), not as ead2rico's `rdf:XMLLiteral`
(which preserves inline HTML formatting). Simpler to get right, and what
matters for search/discovery use of this RDF.

## Install

```bash
python -m venv .venv
.venv/bin/pip install -e ".[test]"
```

## Run

```bash
# All sample records under static/findingaid/sourceData/:
python -m findingaid_etl.cli --source fixtures --out findingaid.ttl

# Just one record, printed to stdout:
python -m findingaid_etl.cli --source fixtures --record-id ARCH03414

# Live OAI-PMH (metadataPrefix=ead), one record:
python -m findingaid_etl.cli --source oai --record-id ARCH00018
```

## Test

```bash
.venv/bin/pytest
```

## Layout

- `findingaid_etl/ead.py` -- lxml namespace map + XPath/text helpers.
- `findingaid_etl/component.py` -- maps one `<did>` + sibling descriptive
  elements to triples on a subject; shared by the top-level record and every
  nested component.
- `findingaid_etl/components.py` -- recursive `<c>`/`<c01>`-`<c12>` walker,
  hierarchical fragment-id minting.
- `findingaid_etl/entities.py` -- creator/subject name entities.
- `findingaid_etl/recordsettype.py` -- `@level` -> RiC-O record-set-type IRI.
- `findingaid_etl/nde_ap.py` -- top-level-record-only NDE AP enrichment.
- `findingaid_etl/harvest.py` -- OAI-PMH client (`metadataPrefix=ead`);
  `static/findingaid/sourceData/` fixtures are cached real records in the
  same shape.

## Container and LDMax execution

The image follows the same layout as the LDMax-prepared `biblio-etl` and
`dataverse-etl` images. The complete production command is:

```sh
python -m findingaid_etl.cli --source oai --stream --out /work/output/data.nt
```

The image's entrypoint is `python -m findingaid_etl.cli`, so the Airflow task
only passes the arguments. Streaming writes N-Triples in batches of 20 finding
aids by default (a single finding aid can already be thousands of triples). It
yields the same RDF as the default Turtle export; mapping, IRIs and vocabulary
are unchanged and no further NT conversion is needed.

The OAI endpoint needs no credentials, and the ETL reads none. Never bake
secrets into the image.

The image defaults to UID 10001, group 0, and also runs as the shared Airflow
runner's UID 50000, group 0. `/app` only needs read access. Mount a writable
`/work/output` owned by the selected UID or writable by group 0 (e.g. mode
0770); the CLI does not create missing parent directories. Output and the OAI
checkpoint file (`data.nt.checkpoint`) go there. `/tmp` covers everything
else, so a read-only root filesystem works.

Build and check locally (repeat with `ARCH=arm64`; needs Buildx/QEMU):

```sh
ARCH=amd64
docker buildx build --platform "linux/$ARCH" --target test --output type=cacheonly .
docker buildx build --platform "linux/$ARCH" --target runtime \
  --build-arg VCS_REF="$(git rev-parse HEAD)" --load -t "archive-etl:$ARCH" .
docker run --rm --platform "linux/$ARCH" --network none --read-only \
  --tmpfs /tmp --tmpfs /work/output:uid=50000,gid=0,mode=0770 \
  --user 50000:0 --entrypoint python "archive-etl:$ARCH" \
  -m findingaid_etl.cli --source fixtures --stream --out /work/output/data.nt
```

The `test` stage runs the full pytest suite without network access, including
`tests/test_cli.py`, which runs the real CLI in subprocesses (with sockets
blocked) and checks that Turtle, stdout and batched N-Triples output are
RDF-equivalent.

### Releases

`.github/workflows/docker.yml` builds and tests pull requests, `ldmax/**`
pushes and manual runs on amd64 and arm64. Only a pushed `vMAJOR.MINOR.PATCH`
tag on a commit already in `origin/main` publishes, to
`ghcr.io/<owner>/archive-etl` with the version, `sha-<commit>` and `latest`
tags. GHCR package visibility is separate from repository visibility: if the
package is private, LDMax needs pull credentials.

### Failure behavior

HTTP failures retry five times, then the run fails. Mapping and filesystem
errors also exit non-zero. A failed stream can leave partial output: do not
publish it. If OAI returns an error or no `<ListRecords>` mid-harvest, the
harvester logs `harvest stopped early` with the last resumption token to
stderr, **but still exits 0**, so successful exit is not proof the full set
was harvested. `--resume-token` appends to the existing output; a run without
it overwrites. `--limit`, `--record-id` and `--resume-token` produce partial
output. An empty export can exit successfully; the shared runner must reject
empty RDF.

The LDMax dataset slug and the Airflow DAG entry are still to be arranged
with LDMax (in `ldmax-etl`); nothing in this repository activates
infrastructure or publishes data.
