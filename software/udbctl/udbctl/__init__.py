"""udbctl - host CLI, JSONL client, YAML recipe runner and device simulator.

This is the first host-software milestone for the Full-Featured Debug Console
(UDB-1). It implements the documented UDB-CTL core commands, a deterministic
simulator, and a host CLI that speaks real JSONL over stdin/stdout (simulator)
or a serial CDC port (real hardware).

See README.md for usage and the simulated-vs-real scope.
"""

from __future__ import annotations

__version__ = "0.1.0"

__all__ = ["__version__"]
