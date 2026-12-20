"""Backend for the Morpheus page. Hermes mounts these routes at /api/plugins/morpheus/."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from fastapi import APIRouter, HTTPException

# Hermes loads this file by path, outside the plugin package, so the core is loaded by path too,
# under its own name. sys.path is left alone: the plugin folder must not shadow Hermes's modules.
if "morpheus_core" not in sys.modules:
    _root = Path(__file__).resolve().parent.parent / "morpheus_core"
    _spec = importlib.util.spec_from_file_location("morpheus_core", _root / "__init__.py",
                                                   submodule_search_locations=[str(_root)])
    _module = importlib.util.module_from_spec(_spec)
    sys.modules["morpheus_core"] = _module
    _spec.loader.exec_module(_module)

from morpheus_core import service  # noqa: E402

router = APIRouter()


@router.get("/state")
def state() -> dict:
    return service.state()


@router.post("/run")
def run() -> dict:
    return {"message": service.run_now(), "state": service.state()}


@router.post("/enabled/{value}")
def set_enabled(value: bool) -> dict:
    return {"message": service.set_enabled(value), "state": service.state()}


@router.post("/proposals/{proposal_id}/{action}")
def act(proposal_id: str, action: str) -> dict:
    if action not in ("save", "skip", "undo"):
        raise HTTPException(status_code=404, detail="unknown action")
    return {"message": getattr(service, action)(proposal_id), "state": service.state()}
