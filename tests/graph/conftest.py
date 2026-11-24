"""Live runs call the content judge and the compiler model. Graph tests turn both off."""

import pytest


@pytest.fixture(autouse=True)
def _no_models(monkeypatch):
    monkeypatch.setenv("VALIDATOR_COMPOSE", "stitch")
    monkeypatch.setenv("VALIDATOR_JUDGE", "off")
