"""Load the evaluation dataset, expand paraphrases into items, and resolve expected values from the oracle."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from evals import oracle

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT = Path(__file__).resolve().parent / "dataset_v2.yaml"
COMPLEXITIES = {"simple_fact", "single_domain_calc", "qualitative", "multi_domain_independent",
                "multi_domain_dependent", "multi_domain_synthesis", "ambiguous_or_unsupported"}
DISPOSITIONS = {"answer", "clarify", "refuse", "gap", "inform"}  # gap, inform: dataset v3 (bank)


@dataclass
class Item:
    id: str
    base_id: str
    question: str
    as_of: str
    tickers: list[str]
    spec: dict  # the base question's full entry (expected values, rubric, trajectory...)
    expected: list[dict] = field(default_factory=list)  # resolved values with provenance

    @property
    def disposition(self) -> str:
        return self.spec["disposition"]

    @property
    def complexity(self) -> str:
        return self.spec["complexity"]


def dataset_hash(path: Path = DEFAULT) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


_BORROWED = ("expected_values", "accept_instead", "prohibited_values", "required_entities", "requires_citation")


def _bases(path: Path) -> dict[str, dict]:
    return {b["base_id"]: b for b in yaml.safe_load(Path(path).read_text())["questions"]}


def load(path: Path = DEFAULT, ids: list[str] | None = None, resolve: bool = True) -> list[Item]:
    data = yaml.safe_load(Path(path).read_text())
    as_of = str(data["as_of"])
    items = []
    for base in data["questions"]:
        if base.get("same_rules_as") or base.get("rubric_from"):  # reuse dataset_v2 rules, never copy them by hand
            v2 = _bases(DEFAULT)
            base = dict(base)
            if base.get("same_rules_as"):
                source = v2[base["same_rules_as"]]
                for key in _BORROWED:
                    if key in source and key not in base:
                        base[key] = source[key]
            if base.get("rubric_from"):
                base["rubric"] = v2[base["rubric_from"]]["rubric"]
        _validate(base)
        for para in base["paraphrases"]:
            item = Item(para["id"], base["base_id"], para["question"], str(base.get("as_of", as_of)),
                        list(base.get("tickers") or []), base)
            if ids and item.id not in ids and item.base_id not in ids:
                continue
            if resolve:
                item.expected = [resolve_value(v, item.as_of) for v in base.get("expected_values") or []]
            items.append(item)
    return items


def resolve_value(entry: dict, as_of: str) -> dict:
    value = _oracle(entry["oracle"], _freeze(entry.get("args") or {}), as_of)
    return {**entry, "value": value["value"], "oracle_detail": value}


@lru_cache(maxsize=None)
def _oracle(name: str, frozen_args: tuple, as_of: str) -> dict:
    args = {k: _thaw(v) for k, v in frozen_args}
    return getattr(oracle, name)(as_of=as_of, **args)


def _freeze(value):
    if isinstance(value, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in value.items()))
    return value


def _thaw(value):
    if isinstance(value, tuple) and value and all(isinstance(x, tuple) and len(x) == 2 for x in value):
        return {k: _thaw(v) for k, v in value}
    return value


def _validate(base: dict) -> None:
    need = ("base_id", "category", "complexity", "disposition", "grading", "paraphrases", "trajectory")
    missing = [k for k in need if k not in base]
    if missing:
        raise ValueError(f"{base.get('base_id')}: missing {missing}")
    if base["complexity"] not in COMPLEXITIES:
        raise ValueError(f"{base['base_id']}: unknown complexity {base['complexity']}")
    if base["disposition"] not in DISPOSITIONS:
        raise ValueError(f"{base['base_id']}: unknown disposition {base['disposition']}")
    if len(base["paraphrases"]) < 1:
        raise ValueError(f"{base['base_id']}: no paraphrases")


def for_run(run_dir: Path) -> list[Item]:
    """The dataset a run folder was generated from (meta.json), not the default one."""
    import json
    path = Path(json.loads((Path(run_dir) / "meta.json").read_text())["dataset"])
    return load(path if path.is_absolute() else ROOT_DIR / path)
