import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.main import api_router
from app.config.settings import settings
from app.core.agent.simple_agent import DEFAULT_SYSTEM_PROMPT, SimpleAgent
from app.core.mcp import MCPClientManager, load_servers
from app.core.skills import default_skill_registry
from app.core.tools import default_registry
from app.utils.llm_client import LLMClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    manager = MCPClientManager(load_servers(settings.MCP_SERVERS_FILE))
    await manager.start()
    skill_snippet = default_skill_registry.system_prompt_snippet()
    system_prompt = DEFAULT_SYSTEM_PROMPT + (f"\n\n{skill_snippet}" if skill_snippet else "")
    app.state.agent = SimpleAgent(
        LLMClient(),
        system_prompt=system_prompt,
        tool_providers=[manager, default_registry],
        max_tool_iters=settings.MCP_MAX_TOOL_ITERS,
    )
    try:
        yield
    finally:
        await manager.stop()


app = FastAPI(title=settings.APP_NAME, version="0.1.0", lifespan=lifespan)
app.include_router(api_router)


@app.get("/")
async def index():
    return FileResponse("app/static/index.html")


app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/health")
def health():
    return {"status": "ok"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.PORT,
        reload=True,
    )
