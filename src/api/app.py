from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sse_starlette.sse import EventSourceResponse
from ..pipeline.orchestrator import run_flow, run_flow_with_prompt
from ..pipeline.stream import StreamEmitter
from ..viz.server import router as viz_router, broadcast_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    asyncio.create_task(broadcast_loop())
    yield


app = FastAPI(lifespan=lifespan)
app.include_router(viz_router)


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/run_sse")
async def run_sse(image_path: str, system_prompt: str | None = None):
    """Run the pipeline and stream stage events via SSE.

    If *system_prompt* is provided, uses LLM-powered listing generation.
    Otherwise uses rule-based listing.
    """
    emitter = StreamEmitter()

    async def event_gen():
        # Yield events as they're collected
        seen = 0

        if system_prompt:
            task = asyncio.create_task(
                run_flow_with_prompt(image_path, system_prompt, emitter=emitter)
            )
        else:
            task = asyncio.create_task(
                run_flow(image_path, emitter=emitter)
            )

        # Poll emitter for new events while pipeline runs
        while not task.done():
            events = emitter.events
            for evt in events[seen:]:
                yield evt.to_sse_dict()
                seen += 1
            await asyncio.sleep(0.1)

        # Drain any remaining events
        for evt in emitter.events[seen:]:
            yield evt.to_sse_dict()

        # Yield final result
        rr = task.result()
        yield {"event": "result", "data": rr.model_dump()}

    return EventSourceResponse(event_gen())


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.api.app:app", host="127.0.0.1", port=8000, reload=False)
