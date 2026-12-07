"""Optional run telemetry: model calls, token usage, latency and tool calls.

Nothing is recorded unless a caller opens a collector:

    with telemetry.collect() as run:
        graph.invoke(...)
    run.calls   # one dict per model call
    run.tools   # one dict per tool call

Graph nodes tag their work with a component name ("coordinator", "fundamental", ...),
so every record says which part of the system made it. The same tag lets an
environment variable pick a different model for one component (see agent.loop.live_model).

Unavailable measurements are stored as None, never as 0.

Nested collectors forward every record to the collector around them, so an outer measurement is complete.
Process-wide meters (evals/budget.py) see every model call whether or not a collector is open, and a guard
can refuse a model call before it is sent (budget exhausted).
"""

from __future__ import annotations

import contextvars
import functools
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field

_component: contextvars.ContextVar[str | None] = contextvars.ContextVar("component", default=None)
_collector: contextvars.ContextVar["Collector | None"] = contextvars.ContextVar("collector", default=None)


_meters: list = []   # callables(record) told about every model call
_guards: list = []   # callables() that raise to refuse a model call before it is sent


@dataclass
class Collector:
    calls: list[dict] = field(default_factory=list)
    tools: list[dict] = field(default_factory=list)
    nodes: list[dict] = field(default_factory=list)
    parent: "Collector | None" = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def add(self, kind: str, record: dict) -> None:
        with self._lock:
            getattr(self, kind).append(record)
        if self.parent is not None:
            self.parent.add(kind, record)


def add_meter(fn) -> None:
    _meters.append(fn)


def add_guard(fn) -> None:
    _guards.append(fn)


def remove(fn) -> None:
    for registry in (_meters, _guards):
        if fn in registry:
            registry.remove(fn)


def before_call() -> None:
    """Called by the model client before each request; a guard may raise to stop it."""
    for guard in list(_guards):
        guard()


@contextmanager
def collect():
    """Record everything that happens inside this block (including LangGraph worker threads)."""
    run = Collector(parent=_collector.get())
    token = _collector.set(run)
    try:
        yield run
    finally:
        _collector.reset(token)


@contextmanager
def component(name: str):
    token = _component.set(name)
    try:
        yield
    finally:
        _component.reset(token)


def current_component() -> str | None:
    return _component.get()


def tagged(name: str, function):
    """Wrap a graph node so its model and tool calls carry this component name and its time is logged."""

    @functools.wraps(function)
    def node(*args, **kwargs):
        start = time.perf_counter()
        started_at = time.time()
        with component(name):
            try:
                return function(*args, **kwargs)
            finally:
                _add("nodes", {
                    "component": name,
                    "started_at": started_at,
                    "seconds": time.perf_counter() - start,
                })

    return node


def record_call(**fields) -> None:
    record = {"component": current_component(), **fields}
    _add("calls", record)
    for meter in list(_meters):
        meter(record)


def record_tool(**fields) -> None:
    _add("tools", {"component": current_component(), **fields})


def _add(kind: str, record: dict) -> None:
    run = _collector.get()
    if run is not None:
        run.add(kind, record)
