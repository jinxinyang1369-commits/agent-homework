import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    APP_NAME = os.getenv("APP_NAME", "ai-agent-framework")
    PORT = int(os.getenv("PORT", "8000"))

    API_KEY = os.getenv("OPENAI_API_KEY", "")
    BASE_URL = os.getenv("OPENAI_API_BASE", "")
    MODEL_NAME = os.getenv("OPENAI_MODEL", "gpt-4")
    API_TIMEOUT = int(os.getenv("API_TIMEOUT", "120"))

    LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "3"))
    LLM_RETRY_INTERVAL = int(os.getenv("LLM_RETRY_INTERVAL", "2"))

    MCP_SERVERS_FILE = os.getenv("MCP_SERVERS_FILE", "./mcp_servers.json")
    MCP_MAX_TOOL_ITERS = int(os.getenv("MCP_MAX_TOOL_ITERS", "25"))

    SKILLS_DIR = os.getenv("SKILLS_DIR", "./skills")


settings = Settings()
