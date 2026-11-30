"""A checkpointed page's records must already be on disk, so resuming from
that checkpoint can't lose them (regression: up to batch_size-1 processed
records used to sit in memory past the checkpoint)."""

from __future__ import annotations

from pathlib import Path

from findingaid_etl.cli import stream_records
from findingaid_etl.fixtures import load_fixture

FIXTURES_DIR = Path(__file__).resolve().parent.parent / "static" / "findingaid" / "sourceData"


def test_page_checkpoint_flushes_pending_records_first(tmp_path: Path):
    out = tmp_path / "out.nt"
    flush_hooks: list = []
    on_disk_at_checkpoint: list[str] = []

    def fake_harvest():
        # One record per page, like the live endpoint; batch_size is larger
        # than the page, so without the hook nothing would be flushed yet.
        for path in sorted(FIXTURES_DIR.glob("*.xml"))[:2]:
            yield load_fixture(path)
            for hook in flush_hooks:
                hook()
            on_disk_at_checkpoint.append(out.read_text(encoding="utf-8"))

    stream_records(fake_harvest(), out, batch_size=50, checkpoint_path=None, flush_hooks=flush_hooks)

    assert "collection/ARCH00018>" in on_disk_at_checkpoint[0]
    assert "collection/ARCH00022>" in on_disk_at_checkpoint[1]
