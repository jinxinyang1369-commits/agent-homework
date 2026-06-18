import json
import logging
from pathlib import Path
from typing import Dict, List, Union

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class StdioServerConfig(BaseModel):
    command: str
    args: List[str] = Field(default_factory=list)
    env: Dict[str, str] = Field(default_factory=dict)


class HttpServerConfig(BaseModel):
    url: str
    headers: Dict[str, str] = Field(default_factory=dict)


ServerConfig = Union[StdioServerConfig, HttpServerConfig]


def _parse_one(name: str, raw: dict) -> ServerConfig:
    if "command" in raw:
        return StdioServerConfig.model_validate(raw)
    if "url" in raw:
        return HttpServerConfig.model_validate(raw)
    raise ValueError(
        f"MCP server '{name}' must have either 'command' (stdio) or 'url' (http)"
    )


def load_servers(path: str) -> Dict[str, ServerConfig]:
    p = Path(path)
    if not p.exists():
        logger.info("MCP servers file %s not found; MCP disabled", path)
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        logger.error("MCP servers file %s is not valid JSON: %s", path, e)
        return {}

    servers_raw = data.get("mcpServers") or {}
    out: Dict[str, ServerConfig] = {}
    for name, raw in servers_raw.items():
        try:
            out[name] = _parse_one(name, raw)
        except Exception as e:
            logger.error("skipping MCP server '%s': %s", name, e)
    return out
