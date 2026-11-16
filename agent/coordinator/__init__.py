"""Route a finance question to Fundamental, Macro, and Quant.

route() decides who runs and rewrites each question. It does not call the
subagents. dispatch() calls the handle() functions the plan named.
"""

from agent.coordinator.resolve import Resolution, resolve
from agent.coordinator.route import Route, Task, route
from agent.coordinator.run import dispatch

__all__ = ["Resolution", "Route", "Task", "dispatch", "resolve", "route"]
