import json

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app.api.routes.chat import ChatRequest
from app.core.agent.simple_agent import SimpleAgent

router = APIRouter(tags=["chat"])


@router.post("/api/chat/stream")
async def chat_stream(req: ChatRequest, request: Request):
    agent: SimpleAgent = request.app.state.agent

    async def generate():
        try:
            async for event in agent.arun_stream(
                [m.model_dump() for m in req.messages]
            ):
                line = json.dumps(event, ensure_ascii=False)
                yield f"data: {line}\n\n"
        except Exception as e:
            err = json.dumps({"type": "error", "text": str(e)}, ensure_ascii=False)
            yield f"data: {err}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
