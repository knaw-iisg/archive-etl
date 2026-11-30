"""The harvester must fail, not quietly stop, when the OAI-PMH endpoint can't
have served the whole set; and the CLI's --manifest must only call a run
complete when it really is."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from lxml import etree

from findingaid_etl import cli, harvest
from findingaid_etl.ead import NS

FIXTURE = Path(__file__).resolve().parent.parent / "static" / "findingaid" / "sourceData" / "ARCH00022.xml"
OAI = NS["oai"]


def _record_xml() -> str:
    root = etree.fromstring(FIXTURE.read_bytes())
    return etree.tostring(root.find("oai:GetRecord/oai:record", NS), encoding="unicode")


RECORD = _record_xml()
DELETED = (f'<record xmlns="{OAI}"><header status="deleted">'
           "<identifier>oai:socialhistoryservices.org:10622/GONE</identifier>"
           "<datestamp>2026-01-01T00:00:00Z</datestamp></header></record>")


def page(records: list[str], token: str | None, size: int | None = 3) -> bytes:
    attrs = f' completeListSize="{size}"' if size is not None else ""
    token_el = f"<resumptionToken{attrs}>{token or ''}</resumptionToken>"
    return (f'<OAI-PMH xmlns="{OAI}"><ListRecords>{"".join(records)}{token_el}'
            "</ListRecords></OAI-PMH>").encode()


def error(code: str) -> bytes:
    return f'<OAI-PMH xmlns="{OAI}"><error code="{code}">detail</error></OAI-PMH>'.encode()


class FakeSession:
    """Serves the given responses in order, one per request."""

    def __init__(self, *responses: bytes):
        self.responses = list(responses)
        self.requests: list[dict] = []

    def get(self, endpoint, params, timeout):
        self.requests.append(params)
        body = self.responses.pop(0)

        class Response:
            content = body

            def raise_for_status(self):
                pass

        return Response()


def run(session, **kwargs):
    stats: dict = {}
    records = list(harvest.harvest_records(session=session, stats=stats, **kwargs))
    return records, stats


def test_full_harvest_reaches_end_and_counts_deleted_records():
    session = FakeSession(page([RECORD], "t1"), page([DELETED], "t2"), page([RECORD], None))
    records, stats = run(session)
    assert len(records) == 2
    assert stats == {"record_count": 3, "expected_records": 3, "reached_end": True}


def test_error_mid_harvest_raises_with_resume_token():
    session = FakeSession(page([RECORD], "t1"), error("badResumptionToken"))
    with pytest.raises(harvest.HarvestIncomplete, match="badResumptionToken.*--resume-token t1"):
        run(session)


def test_missing_list_records_mid_harvest_raises():
    session = FakeSession(page([RECORD], "t1"), f'<OAI-PMH xmlns="{OAI}"/>'.encode())
    with pytest.raises(harvest.HarvestIncomplete, match="no <ListRecords>"):
        run(session)


def test_empty_set_on_first_page_is_not_an_error():
    records, stats = run(FakeSession(error("noRecordsMatch")))
    assert records == [] and stats["reached_end"] is True


def test_other_error_on_first_page_raises():
    with pytest.raises(harvest.HarvestIncomplete, match="first page.*badArgument"):
        run(FakeSession(error("badArgument")))


def test_repeated_resumption_token_raises():
    session = FakeSession(page([RECORD], "t1"), page([RECORD], "t1"))
    with pytest.raises(harvest.HarvestIncomplete, match="repeated resumption token"):
        run(session)


def test_changed_list_size_raises():
    session = FakeSession(page([RECORD], "t1", size=3), page([RECORD], "t2", size=4))
    with pytest.raises(harvest.HarvestIncomplete, match="changed from 3 to 4"):
        run(session)


def test_short_count_raises():
    session = FakeSession(page([RECORD], "t1"), page([RECORD], None))
    with pytest.raises(harvest.HarvestIncomplete, match="served 2 records but completeListSize is 3"):
        run(session)


def test_resumed_harvest_skips_count_check():
    records, stats = run(FakeSession(page([RECORD], None)), resume_token="t5")
    assert len(records) == 1 and stats["reached_end"] is True


def test_get_record_error_raises():
    with pytest.raises(harvest.HarvestIncomplete, match="idDoesNotExist"):
        run(FakeSession(error("idDoesNotExist")), identifier="oai:x:10622/NOPE")


def _cli(monkeypatch, tmp_path, session, *args):
    real = harvest.harvest_records
    monkeypatch.setattr(harvest, "harvest_records", lambda **kw: real(session=session, **kw))
    out, manifest = tmp_path / "data.nt", tmp_path / "completion.json"
    status = cli.main(["--source", "oai", "--stream", "--out", str(out), "--manifest", str(manifest), *args])
    return status, out, manifest


def test_manifest_complete_for_full_oai_harvest(monkeypatch, tmp_path):
    session = FakeSession(page([RECORD], "t1"), page([DELETED], "t2"), page([RECORD], None))
    status, out, manifest = _cli(monkeypatch, tmp_path, session)
    assert status == 0 and out.stat().st_size > 0
    data = json.loads(manifest.read_text())
    assert data["complete"] is True
    assert (data["record_count"], data["expected_records"], data["mapped_records"]) == (3, 3, 2)


def test_manifest_partial_with_limit(monkeypatch, tmp_path):
    session = FakeSession(page([RECORD], "t1"), page([RECORD], "t2"), page([RECORD], None))
    status, _, manifest = _cli(monkeypatch, tmp_path, session, "--limit", "1")
    assert status == 0
    data = json.loads(manifest.read_text())
    assert data["complete"] is False and data["limited"] is True


def test_failed_harvest_writes_no_manifest_and_removes_stale_one(monkeypatch, tmp_path):
    (tmp_path / "completion.json").write_text('{"complete": true}')
    session = FakeSession(page([RECORD], "t1"), error("badResumptionToken"))
    with pytest.raises(harvest.HarvestIncomplete):
        _cli(monkeypatch, tmp_path, session)
    assert not (tmp_path / "completion.json").exists()
    # The last good page is checkpointed, so the run can be resumed.
    assert (tmp_path / "data.nt.checkpoint").read_text() == "t1"


def test_manifest_for_fixtures_is_never_complete(tmp_path):
    manifest = tmp_path / "completion.json"
    assert cli.main(["--stream", "--out", str(tmp_path / "data.nt"), "--manifest", str(manifest)]) == 0
    data = json.loads(manifest.read_text())
    assert data["complete"] is False and data["source"] == "fixtures"
