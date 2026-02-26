from __future__ import annotations

import asyncio

from fastapi import FastAPI
from sse_starlette.sse import EventSourceResponse
from ..pipeline.orchestrator import run_flow
from ..viz.server import router as viz_router, broadcast_loop

app = FastAPI()
app.include_router(viz_router)


@app.on_event("startup")
async def startup():
    asyncio.create_task(broadcast_loop())


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/run_sse")
async def run_sse(image_path: str):
    async def event_gen():
        yield {"event": "start", "data": {"image_path": image_path}}
        rr = await run_flow(image_path)
        yield {"event": "run_complete", "data": rr.model_dump()}
    return EventSourceResponse(event_gen())


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.api.app:app", host="127.0.0.1", port=8000, reload=False)
