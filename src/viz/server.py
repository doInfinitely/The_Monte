"""Visualization REST + WebSocket endpoints (mounted on the main FastAPI app)."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Query
from fastapi.responses import FileResponse, HTMLResponse

from ..mcts.tree import MCTSTree
from ..mcts.ucb import ucb_components
from ..mcts.parallel import WorkerPool
from ..mcts.events import EventStore
from .snapshot import tree_snapshot, compute_metrics
from .params import TuningParams

STATIC_DIR = Path(__file__).parent / "static"

router = APIRouter(prefix="/viz", tags=["viz"])

# -- shared state (set by app startup) ------------------------------------
# These are populated by the app when an MCTS run starts.
_tree: Optional[MCTSTree] = None
_pool: Optional[WorkerPool] = None
_event_store: Optional[EventStore] = None
_params: TuningParams = TuningParams()
_tuning_agent = None  # Optional[TuningAgent] — set via configure()
_runner = None  # Optional[MCTSRunner] — set via configure()


def configure(
    tree: MCTSTree,
    pool: WorkerPool,
    event_store: EventStore,
    params: Optional[TuningParams] = None,
    tuning_agent=None,
    runner=None,
) -> None:
    """Wire up shared MCTS state for the viz endpoints."""
    global _tree, _pool, _event_store, _params, _tuning_agent, _runner
    _tree = tree
    _pool = pool
    _event_store = event_store
    if params is not None:
        _params = params
    if tuning_agent is not None:
        _tuning_agent = tuning_agent
    if runner is not None:
        _runner = runner


# -- static dashboard ------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
async def dashboard():
    index = STATIC_DIR / "index.html"
    if index.exists():
        return HTMLResponse(index.read_text())
    return HTMLResponse("<h1>Dashboard not found</h1>")


@router.get("/static/{filename}")
async def static_file(filename: str):
    fp = STATIC_DIR / filename
    if fp.exists():
        return FileResponse(fp)
    return HTMLResponse("Not found", status_code=404)


# -- REST endpoints --------------------------------------------------------

@router.get("/snapshot")
async def snapshot():
    if _tree is None:
        return {"error": "No MCTS run active"}
    return tree_snapshot(_tree, _pool, _params.c, _params.vl_n, _params.vl_w)


@router.get("/events")
async def events(since: float = 0.0, until: Optional[float] = None):
    if _event_store is None:
        return {"events": []}
    evts = _event_store.get_events(since_t=since, until_t=until)
    return {
        "events": [
            {
                "t": e.t,
                "worker_id": e.worker_id,
                "event_type": e.event_type,
                "node_id": e.node_id,
                "path": e.path,
                "meta": e.meta,
            }
            for e in evts
        ]
    }


@router.get("/metrics")
async def metrics(window: float = Query(60.0)):
    if _event_store is None:
        return {"error": "No event store"}
    return compute_metrics(
        _event_store,
        window_seconds=window,
        tree=_tree,
        c=_params.c,
        vl_n=_params.vl_n,
        vl_w=_params.vl_w,
    )


@router.get("/node/{node_id}/ucb_probe")
async def ucb_probe(node_id: str):
    if _tree is None:
        return {"error": "No MCTS run active"}
    try:
        parent = _tree.get_node(node_id)
    except KeyError:
        return {"error": f"Node {node_id} not found"}
    children = _tree.get_children(node_id)
    components = [
        ucb_components(ch, parent, _params.c, _params.vl_n, _params.vl_w)
        for ch in children
    ]
    components.sort(key=lambda d: d["ucb_total"], reverse=True)
    return {"node_id": node_id, "children": components}


@router.get("/compare")
async def compare(a: str = Query(...), b: str = Query(...)):
    if _tree is None:
        return {"error": "No MCTS run active"}
    result = {}
    for label, nid in [("a", a), ("b", b)]:
        try:
            n = _tree.get_node(nid)
            result[label] = {
                "node_id": n.node_id,
                "N": n.N,
                "Q": n.Q,
                "W": n.W,
                "VL": n.VL,
                "depth": n.depth,
                "operator": n.created_by_operator,
                "children_count": len(n.children),
                "prompt_text": n.prompt_text,
            }
        except KeyError:
            result[label] = {"error": f"Node {nid} not found"}
    return result


# -- tuning agent ----------------------------------------------------------

@router.post("/agent/run")
async def agent_run():
    if _tuning_agent is None:
        return {"error": "No tuning agent configured"}
    try:
        result = await _tuning_agent.run_once()
        return result
    except Exception as exc:
        return {"error": str(exc)}


@router.get("/agent/last")
async def agent_last():
    if _tuning_agent is None:
        return {"error": "No tuning agent configured"}
    return _tuning_agent.last_result or {"diagnosis": "No results yet"}


@router.post("/agent/approve")
async def agent_approve():
    if _tuning_agent is None:
        return {"error": "No tuning agent configured"}
    return _tuning_agent.approve_pending()


@router.post("/agent/reject")
async def agent_reject():
    if _tuning_agent is None:
        return {"error": "No tuning agent configured"}
    return _tuning_agent.reject_pending()


# -- runner config ---------------------------------------------------------

@router.get("/config")
async def get_config():
    if _runner is None:
        return {"error": "No runner configured"}
    cfg = _runner.cfg
    return {"expand_batch": cfg.expand_batch, "pw_k": cfg.pw_k, "pw_alpha": cfg.pw_alpha}


@router.post("/config")
async def set_config(body: Dict[str, Any]):
    if _runner is None:
        return {"error": "No runner configured"}
    cfg = _runner.cfg
    for key in ("expand_batch", "pw_k", "pw_alpha"):
        if key in body:
            setattr(cfg, key, type(getattr(cfg, key))(body[key]))
    return {"expand_batch": cfg.expand_batch, "pw_k": cfg.pw_k, "pw_alpha": cfg.pw_alpha}


# -- params ----------------------------------------------------------------

@router.get("/params")
async def get_params():
    return _params.get()


@router.post("/params")
async def set_params(body: Dict[str, Any]):
    try:
        result = _params.update(
            c=body.get("c"),
            vl_n=body.get("vl_n"),
            vl_w=body.get("vl_w"),
            event_store=_event_store,
            source=body.get("source", "human"),
        )
        return result
    except ValueError as exc:
        return {"error": str(exc)}


# -- WebSocket live push ---------------------------------------------------

_ws_clients: list[WebSocket] = []


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    _ws_clients.append(ws)
    try:
        while True:
            # keep connection alive; client can also send commands
            data = await ws.receive_text()
            # echo ack
            await ws.send_text(json.dumps({"ack": True}))
    except WebSocketDisconnect:
        _ws_clients.remove(ws)


async def broadcast_loop(interval: float = 2.0) -> None:
    """Background task pushing snapshots to all WS clients."""
    while True:
        await asyncio.sleep(interval)
        if _tree is None or not _ws_clients:
            continue
        snap = tree_snapshot(_tree, _pool, _params.c, _params.vl_n, _params.vl_w)
        payload = json.dumps(snap, default=str)
        dead: list[WebSocket] = []
        for ws in list(_ws_clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            _ws_clients.remove(ws)
