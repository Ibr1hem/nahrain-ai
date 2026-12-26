"""Tool handler modules.

Phase 3: the canonical tool list lives in services/ai/registry/tools.py.
The orchestrator looks up handlers through the registry's dotted-path
references; the modules in this package only need to define the handler
functions themselves.
"""
# Importing modules eagerly is fine — they're side-effect-free.
from . import expert_knowledge, geography, ml, platform_data, simulation  # noqa: F401
