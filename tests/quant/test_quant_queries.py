"""The quant_run rows in tests/queries.yaml, run through Quant's bound tools on the real snapshot.

Each expected number is recomputed here from data/quant/prices.parquet with plain
pandas/NumPy. Nothing below imports a Quant tool helper. Skipped when the snapshot
has not been built (python -m agent.quant.ingest).
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from agent.quant.handle import tools

ROOT = Path(__file__).resolve().parents[2]
QUERIES = ROOT / "tests" / "queries.yaml"
PRICES = ROOT / "data" / "quant" / "prices.parquet"
YEARS = {"1y": 1, "3y": 3, "5y": 5}

pytestmark = pytest.mark.skipif(not PRICES.is_file(), reason="no Quant snapshot; run python -m agent.quant.ingest")


def _rows():
    return [row for row in yaml.safe_load(QUERIES.read_text()) if row.get("quant_run")]


@pytest.fixture(scope="module")
def wide():
    frame = pd.read_parquet(PRICES)
    return frame.pivot(index="date", columns="ticker", values="close")


def _window(wide, names, as_of, window):
    stop = min(pd.Timestamp(as_of), wide.index.max())
    begin = stop - pd.DateOffset(years=YEARS[window])
    return wide.loc[(wide.index >= begin) & (wide.index <= stop), names].dropna()


def _call(row):
    bound = {tool.name: tool.function for tool in tools(tuple(row["tickers"]), row["as_of"])}
    return bound[row["quant"]["tool"]](**row["quant"]["args"])


def _pick(rows, expect):
    keys = ("metric", "ticker", "method")
    hits = [r for r in rows if all(r.get(k) == expect[k] for k in keys if k in expect)]
    assert hits, expect
    return hits


@pytest.mark.parametrize("row", _rows(), ids=lambda row: row["id"])
def test_quant_row(row, wide):
    q, expect, as_of = row["quant"], row["quant"]["expect"], row["as_of"]
    args = q["args"]

    if "error" in expect:
        with pytest.raises(ValueError, match=expect["error"]):
            _call(row)
        return

    if "value_from_fundamental" in q:
        from agent.fundamental.tools.get_financials import get_financials

        spec = q["value_from_fundamental"]
        lines = get_financials(row["tickers"][0], spec["statement"], spec["period"], as_of=as_of)
        eps = float(lines.loc[lines["concept"] == spec["concept"], "value"].iloc[0])
        args = dict(args, value=eps)
        bound = {tool.name: tool.function for tool in tools(tuple(row["tickers"]), as_of)}
        out = bound[q["tool"]](**args)
        price = wide[row["tickers"][0]].loc[:as_of].dropna().iloc[-1]
        assert _pick(out, expect)[0]["value"] == pytest.approx(price / eps)
        return

    out = _call(row)
    got = _pick(out, expect)
    tool = q["tool"]

    if tool == "return_stats":
        name = args["tickers"][0]
        close = _window(wide, [name], as_of, args["window"])[name]
        ret = close.pct_change().dropna()
        if expect["metric"] == "sharpe":
            want = ret.mean() * 252 / (ret.std(ddof=1) * np.sqrt(252))
            assert got[0]["risk_free"] == expect["risk_free"]
        else:
            want = close.iloc[-1] / close.iloc[0] - 1
        assert got[0]["value"] == pytest.approx(want)

    elif tool == "portfolio_risk":
        w = args["weights"]
        ret = _window(wide, list(w), as_of, args.get("window", "5y")).pct_change().dropna()
        port = sum(weight * ret[name] for name, weight in w.items())
        h = args.get("horizon_days", 1)
        if h > 1:
            port = (1 + port).rolling(h).apply(np.prod, raw=True).dropna() - 1
        conf = args.get("confidence", 0.95)
        want = -np.quantile(port.to_numpy(), 1 - conf)
        assert got[0]["value"] == pytest.approx(want)
        assert got[0]["confidence"] == expect["confidence"] and got[0]["horizon_days"] == expect["horizon_days"]
        if "notional" in expect:
            assert got[0]["loss_amount"] == pytest.approx(want * expect["notional"])

    elif tool == "stress_test" and args["scenario"] == "factor":
        w = args["weights"]
        ret = _window(wide, list(dict.fromkeys(list(w) + [args["factor"]])), as_of, args["window"]).pct_change().dropna()
        X = np.column_stack([np.ones(len(ret)), ret[args["factor"]]])
        want = sum(weight * np.linalg.lstsq(X, ret[name].to_numpy(), rcond=None)[0][1] * args["shock"]
                   for name, weight in w.items())
        assert got[0]["value"] == pytest.approx(want)

    elif tool == "stress_test":
        w = args["weights"]
        span = wide.loc[expect["start"]:expect["end"], list(w)]
        want = sum(weight * (span[name].dropna().iloc[-1] / span[name].dropna().iloc[0] - 1) for name, weight in w.items())
        assert got[0]["value"] == pytest.approx(want)
        assert got[0]["start"] == expect["start"] and got[0]["end"] == expect["end"]

    elif tool == "correlation":
        names = args["tickers"]
        ret = _window(wide, names, as_of, args["window"]).pct_change().dropna()
        assert len(got) == expect["pairs"]
        for r in got:
            a, b = r["pair"]
            assert r["value"] == pytest.approx(np.corrcoef(ret[a], ret[b])[0, 1])

    else:
        raise AssertionError(f"no independent check for {tool}")

    for r in got:
        assert pd.Timestamp(r["end"]) <= pd.Timestamp(as_of)
        assert r["display"]
