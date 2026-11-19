"""Build data/fundamentals/embeddings-sample.parquet from chunks.parquet.

Embeds the sampled companies' chunks (company name, a newline, the chunk text)
with BAAI/bge-small-en-v1.5 through fastembed and stores float16 vectors. The
21 companies take about 22 minutes on a laptop CPU.

    python -m agent.fundamental.ingest.embed_sample
"""

from __future__ import annotations

import time

import numpy as np
import pandas as pd

from agent.fundamental.store.snapshot import snapshot_dir
from agent.fundamental.tools.search_filings import _SAMPLE, _embed_input, _load_model

TICKERS = (
    "AAPL", "AMZN", "BA", "CAT", "COST", "CSCO", "DE", "DIS", "GOOG", "HD", "JNJ",
    "JPM", "KO", "MSFT", "NKE", "NVDA", "PEP", "PFE", "PG", "UNH", "WMT",
)
MODEL_VERSION = "bge-small-en-v1.5-document"


def main() -> None:
    directory = snapshot_dir()
    chunks = pd.read_parquet(directory / "chunks.parquet")
    ciks = set(chunks.loc[chunks["ticker"].isin(TICKERS), "cik"])
    missing = set(TICKERS) - set(chunks["ticker"])
    if missing:
        raise SystemExit(f"not in chunks.parquet: {', '.join(sorted(missing))}")
    rows = chunks[chunks["cik"].isin(ciks)].reset_index(drop=True)
    print(f"{len(rows)} chunks from {len(ciks)} companies", flush=True)

    start = time.time()
    texts = [_embed_input(row) for row in rows.to_dict("records")]
    vectors = np.array(list(_load_model().embed(texts, batch_size=64)), dtype=np.float32)
    print(f"embedded in {time.time() - start:.0f}s", flush=True)

    rows["vector"] = list(vectors.astype(np.float16))
    rows["model"] = MODEL_VERSION
    path = directory / _SAMPLE
    rows.to_parquet(path, index=False)
    print(f"wrote {path} ({path.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
