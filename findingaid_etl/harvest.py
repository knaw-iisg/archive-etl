"""OAI-PMH harvesting of IISG's EAD finding aids, producing the same
``{"header": ..., "ead": <element>}`` shape used by
``static/findingaid/sourceData/*.xml`` fixtures via ``ead.record_from_oai``."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator

import requests

from .ead import find, findall, parse, record_from_oai

ENDPOINT = "https://api.socialhistoryservices.org/solr/all/oai"
METADATA_PREFIX = "ead"
DEFAULT_SET = "iish.archieven"

_MAX_RETRIES = 5
_RETRY_BACKOFF_SECONDS = 3


def _get_with_retry(http: requests.Session, endpoint: str, params: dict, timeout: float) -> requests.Response:
    """A full harvest makes thousands of requests over tens of minutes;
    transient connection drops are expected, not exceptional (observed
    directly against this same endpoint during development)."""
    last_error: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            resp = http.get(endpoint, params=params, timeout=timeout)
            resp.raise_for_status()
            return resp
        except requests.exceptions.RequestException as exc:
            last_error = exc
            if attempt < _MAX_RETRIES - 1:
                time.sleep(_RETRY_BACKOFF_SECONDS * (attempt + 1))
    raise last_error


class HarvestIncomplete(RuntimeError):
    """The OAI-PMH endpoint stopped serving the set before its end: an error
    document, a missing ``<ListRecords>``, a repeated resumption token, or a
    record count that disagrees with ``completeListSize``. Raised rather than
    returned so a scheduled run fails instead of publishing part of the set."""


def harvest_records(
    *,
    endpoint: str = ENDPOINT,
    metadata_prefix: str = METADATA_PREFIX,
    set_spec: str | None = DEFAULT_SET,
    identifier: str | None = None,
    session: requests.Session | None = None,
    timeout: float = 120,
    resume_token: str | None = None,
    on_page: callable = None,
    stats: dict | None = None,
) -> Iterator[dict]:
    """``resume_token`` restarts a previously interrupted ``ListRecords``
    harvest from that resumption token. ``on_page(resumption_token)`` is
    called after each page if given, so a caller can persist a checkpoint.

    If ``stats`` is given it is filled in as the harvest goes:
    ``record_count`` (every ``<record>`` served, deleted ones included),
    ``expected_records`` (the endpoint's ``completeListSize``, if it sends one)
    and ``reached_end`` (True only once the last page has been processed).
    Raises :class:`HarvestIncomplete` when the set cannot have been served
    in full.
    """
    http = session or requests.Session()
    if stats is None:
        stats = {}
    stats.update(record_count=0, expected_records=None, reached_end=False)

    if identifier is not None:
        params = {"verb": "GetRecord", "identifier": identifier, "metadataPrefix": metadata_prefix}
        resp = _get_with_retry(http, endpoint, params, timeout)
        root = parse(resp.content)
        error = find(root, "oai:error")
        if error is not None:
            raise HarvestIncomplete(f"GetRecord {identifier}: {_describe(error)}")
        record_el = find(root, "oai:GetRecord/oai:record")
        if record_el is None:
            raise HarvestIncomplete(f"GetRecord {identifier}: no <record> in the response")
        stats["record_count"] = 1
        record = record_from_oai(record_el)
        if record:
            yield record
        stats["reached_end"] = True
        return

    initial_params = {"verb": "ListRecords", "metadataPrefix": metadata_prefix}
    if set_spec:
        initial_params["set"] = set_spec

    resumption_token = resume_token
    seen_tokens: set[str] = set()
    first_page = True
    while True:
        request_params = {"verb": "ListRecords", "resumptionToken": resumption_token} if resumption_token else initial_params

        resp = _get_with_retry(http, endpoint, request_params, timeout)
        root = parse(resp.content)
        list_records = find(root, "oai:ListRecords")
        if list_records is None:
            error = find(root, "oai:error")
            # Only a fresh harvest's first page may legitimately be empty.
            if first_page and resume_token is None and error is not None and error.get("code") == "noRecordsMatch":
                stats["reached_end"] = True
                return
            detail = _describe(error) if error is not None else "no <ListRecords>"
            raise HarvestIncomplete(
                f"harvest stopped early ({detail}) after {stats['record_count']} records; "
                f"resume with --resume-token {resumption_token}" if resumption_token else
                f"harvest failed on its first page ({detail})"
            )
        first_page = False

        for record_el in findall(list_records, "oai:record"):
            stats["record_count"] += 1
            record = record_from_oai(record_el)
            if record:
                yield record
            else:
                identifier = find(record_el, "oai:header/oai:identifier")
                status = find(record_el, "oai:header")
                status = status.get("status") if status is not None else None
                if status != "deleted":
                    ident = identifier.text if identifier is not None else "?"
                    print(f"skipped record without EAD metadata: {ident}", file=sys.stderr)

        token_el = find(list_records, "oai:resumptionToken")
        token_text = (token_el.text or "").strip() if token_el is not None else ""
        size = token_el.get("completeListSize") if token_el is not None else None
        if size is not None:
            size = int(size)
            if stats["expected_records"] not in (None, size):
                raise HarvestIncomplete(
                    f"completeListSize changed from {stats['expected_records']} to {size} during the harvest"
                )
            stats["expected_records"] = size
        if token_text:
            if token_text in seen_tokens:
                raise HarvestIncomplete(f"OAI endpoint repeated resumption token {token_text}")
            seen_tokens.add(token_text)
        if on_page is not None:
            on_page(token_text or None)
        if not token_text:
            # A resumed harvest only sees the tail of the set, so its count
            # can't be checked against the full list size.
            expected = stats["expected_records"]
            if resume_token is None and expected is not None and stats["record_count"] != expected:
                raise HarvestIncomplete(
                    f"served {stats['record_count']} records but completeListSize is {expected}"
                )
            stats["reached_end"] = True
            return
        resumption_token = token_text


def _describe(error) -> str:
    return f"{error.get('code')}: {(error.text or '').strip()}".rstrip(": ")
