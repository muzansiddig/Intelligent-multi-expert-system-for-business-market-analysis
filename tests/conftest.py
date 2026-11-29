"""Shared pytest fixtures and lightweight fallback when crewai is not installed in global Python."""

from __future__ import annotations

import sys
import types

from pydantic import BaseModel

if "crewai" not in sys.modules:
    try:
        import crewai  # noqa: F401
    except ImportError:
        crewai_mod = types.ModuleType("crewai")
        crewai_tools_mod = types.ModuleType("crewai.tools")

        class _StubBaseTool(BaseModel):
            name: str = ""
            description: str = ""
            args_schema: type = BaseModel

            def run(self, **kwargs):
                return self._run(**kwargs)

        crewai_tools_mod.BaseTool = _StubBaseTool  # type: ignore[attr-defined]
        sys.modules["crewai"] = crewai_mod
        sys.modules["crewai.tools"] = crewai_tools_mod
