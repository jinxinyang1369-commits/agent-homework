from typing import List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.core.agent.simple_agent import SimpleAgent

router = APIRouter(tags=["chat"])


class ChatMessage(BaseModel):
    role: str = Field(..., description="user / assistant / system")
    content: str = Field(..., description="message content")


class ChatRequest(BaseModel):
    messages: List[ChatMessage]
    thread_id: Optional[str] = Field(
        None, description="预留：后续接入 memory 时按此分桶"
    )


class ChatResponse(BaseModel):
    content: str


@router.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, request: Request) -> ChatResponse:
    agent: SimpleAgent = request.app.state.agent
    try:
        content = await agent.arun([m.model_dump() for m in req.messages])
        return ChatResponse(content=content)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM call failed: {e}")
