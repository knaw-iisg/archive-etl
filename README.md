# archive-etl

IISG's archives pipeline. Maps the OAI-PMH-harvested EAD 2002 finding aids
(archival inventories) of IISG's archives to RDF: each archive's
collection-level description plus the full nested hierarchy of
series/subseries/files/items below it, every level interlinked via
`sdo:isPartOf`.

> **Formerly `findingaid-etl`.** Renamed on 2026-11-30 because it is *the*
> archives pipeline: it describes the archives themselves; the finding aid is
> only its source format. The Python package followed in v0.2.0 (`findingaid_etl`
> became `archive_etl`, and `static/findingaid/` became `static/archive/`); the
> named graph is still `https://iisg.amsterdam/graph/findingaid` and the
> nightly output is still `findingaid.nt`. The earlier MARC-based archives
> pipeline, which held these names before, is now
> [archive-marc-etl](https://github.com/knaw-iisg/archive-marc-etl) (retired).
> Its package was also called `archive_etl`: don't install both in one
> environment.
> The collection-level `collection:<id>` IRIs are unchanged from that pipeline,
> and the dataset is again `https://iisg.amsterdam/id/dataset/archive`
> ("IISH Archives"); this pipeline used `dataset/findingaid` until then.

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

**Names are shared resources.** Each creator (`<origination>`) and access point
(`<controlaccess>`) becomes `archive-name:<key>`
(`https://iisg.amsterdam/id/archive-name/persname-5c07f0690b03395b` for "Marx, Karl"),
not a blank node. The key is the EAD element plus the exact heading, which is how
ArchivesSpace's exporter writes an agent or subject record, so the same name in several
archives is one resource. [authorities-etl](https://github.com/knaw-iisg/authorities-etl)
publishes links on the same IRIs (IISG authority, VIAF, Wikidata, AAT, each with PROV-O
provenance), so merging the graphs links the archives to those. The key function lives in
both repos (`archive_etl/archive_names.py`, `authorities_etl/archive_names/keys.py`);
both test suites pin the same test vectors. The heading is `sdo:name "…"@und`, as in
authorities-etl.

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
# All sample records under static/archive/sourceData/:
python -m archive_etl.cli --source fixtures --out archive.ttl

# Just one record, printed to stdout:
python -m archive_etl.cli --source fixtures --record-id ARCH03414

# Live OAI-PMH (metadataPrefix=ead), one record:
python -m archive_etl.cli --source oai --record-id ARCH00018
```

## Test

```bash
.venv/bin/pytest
```

## Layout

- `archive_etl/ead.py` -- lxml namespace map + XPath/text helpers.
- `archive_etl/component.py` -- maps one `<did>` + sibling descriptive
  elements to triples on a subject; shared by the top-level record and every
  nested component.
- `archive_etl/components.py` -- recursive `<c>`/`<c01>`-`<c12>` walker,
  hierarchical fragment-id minting.
- `archive_etl/entities.py` -- creator/subject name entities.
- `archive_etl/archive_names.py` -- `archive-name:<key>` IRIs for those names (shared with authorities-etl).
- `archive_etl/recordsettype.py` -- `@level` -> RiC-O record-set-type IRI.
- `archive_etl/nde_ap.py` -- top-level-record-only NDE AP enrichment.
- `archive_etl/harvest.py` -- OAI-PMH client (`metadataPrefix=ead`);
  `static/archive/sourceData/` fixtures are cached real records in the
  same shape.

## Container and LDMax execution

The image follows the same layout as the LDMax-prepared `biblio-etl` and
`dataverse-etl` images. The complete production command is:

```sh
python -m archive_etl.cli --source oai --stream --out /work/output/data.nt \
  --manifest /work/output/completion.json
```

The image's entrypoint is `python -m archive_etl.cli`, so the Airflow task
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
  -m archive_etl.cli --source fixtures --stream --out /work/output/data.nt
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
errors also exit non-zero. A harvest that cannot have covered the whole set
also fails, with `HarvestIncomplete`:

- OAI returns an error document, or a page without `<ListRecords>`. The one
  exception is `noRecordsMatch` on the first page of a fresh harvest: an
  empty set, which exits 0 with empty output.
- The endpoint repeats a resumption token.
- `completeListSize` changes during the harvest.
- At the end, the number of `<record>`s served (deleted ones included) differs
  from `completeListSize`. A run started with `--resume-token` skips this
  check, since it only sees the tail of the set.

`--record-id` fails the same way if the record doesn't exist. A failed stream
can leave partial output: do not publish it. The checkpoint file
(`data.nt.checkpoint`) then holds the last good resumption token, and the error
message gives the matching `--resume-token`. `--resume-token` appends to the
existing output; a run without it overwrites.

`--manifest PATH` writes a JSON completion manifest after a successful run:

```json
{"complete": true, "source": "oai", "record_count": 5557,
 "expected_records": 5557, "mapped_records": 5556, "limited": false,
 "guard": "archive-etl-oai-v1"}
```

(A full harvest on 2026-11-30.) `record_count` is every record the endpoint
served and is what's checked against `completeListSize`; `mapped_records` can
be lower, because records without EAD metadata are skipped (that day,
`ARCH04804`).

`complete` is true only for a full `--source oai` harvest that reached the end
of the set, without `--limit`, `--record-id` or `--resume-token`. A failed run
writes no manifest and removes any old one at that path. LDMax's runtime reads
`/work/output/completion.json` to label a distribution complete or partial.
An empty export can exit successfully; the shared runner must reject empty RDF.

The LDMax dataset slug and the Airflow DAG entry are still to be arranged
with LDMax (in `ldmax-etl`); nothing in this repository activates
infrastructure or publishes data.
