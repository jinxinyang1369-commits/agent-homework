from fastapi import APIRouter

from app.api.routes import chat, chat_stream

api_router = APIRouter()
api_router.include_router(chat.router)
api_router.include_router(chat_stream.router)
