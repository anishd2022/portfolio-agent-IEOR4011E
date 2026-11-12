"""The frozen 10-Ks and the chunks cut from them are in the repo."""

from pathlib import Path

import pandas as pd

SECTIONS = Path(__file__).resolve().parents[2] / "data" / "fundamentals" / "sections"
CHUNKS = Path(__file__).resolve().parents[2] / "data" / "fundamentals" / "chunks.parquet"


def test_every_filed_10k_has_a_document_and_chunks():
    documents = list(SECTIONS.glob("*/*/document.md"))
    ciks = {path.parents[1].name for path in documents}
    assert len(documents) == 498
    assert len(ciks) == 498
    assert "0002089271" not in ciks
    assert "0002128626" not in ciks
    frame = pd.read_parquet(CHUNKS, columns=["cik", "accession"])
    assert len(frame) == 492547
    assert set(frame["cik"]) == ciks
    exxon = frame.loc[frame["cik"] == "0000034088", "accession"]
    apple = frame.loc[frame["cik"] == "0000320193", "accession"]
    assert set(exxon) == {"0000034088-26-000045"}
    assert set(apple) == {"0000320193-26-000026"}
