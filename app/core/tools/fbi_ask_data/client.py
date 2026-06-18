"""ChatBI 客户端逻辑（从源 fbi_ask_data skill 的 5 个脚本合并而来）。

源脚本是 CLI 形态：utils.py + chat_bi_session.py + create_chat.py +
query_chat_result.py + search_report.py。这里合并成纯 Python 函数：
- 去掉 __main__ argv 解析、stdout print、sys.exit；
- read_config / 远程系统配置 / agentId 查询都加缓存（避免每次工具调用打远程）；
- poll_until_finished 改造成 query_chat_once：30 秒短轮询并返回 {finished, ...}，
  让 LLM 自己驱动多次调用，避免单次工具调用阻塞 30 分钟。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional

import requests
import yaml

from app.core.tools.fbi_ask_data.session_store import (
    is_session_expired,
    read_session,
    write_session,
)

logger = logging.getLogger(__name__)

# parents: [0]=fbi_ask_data, [1]=tools, [2]=core, [3]=app
_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "fbi_ask_data.yaml"

_SUPPORT_AGENTS = [
    "analysis", "odps_table_analysis", "askData", "reportAnalysis",
    "quickAnalysis", "visualizeDataReport", "indicatorInspection",
    "find_odps_table", "find_report",
]

_HTTP_TIMEOUT = 30
_REMOTE_CONFIG_TIMEOUT = 10


# === 配置 ===

@lru_cache(maxsize=1)
def _read_local_config() -> Dict[str, Any]:
    with open(_CONFIG_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _build_api_url(server_domain: str, path: str, config: Optional[Dict[str, Any]] = None) -> str:
    url = f"{server_domain}{path}"
    if config and config.get("isGrayEnv") is True:
        sep = "&" if "?" in url else "?"
        url = f"{url}{sep}isGrayEnv=true"
    return url


@lru_cache(maxsize=1)
def _fetch_remote_system_config_cached() -> Dict[str, Any]:
    cfg = _read_local_config()
    server_domain = cfg.get("server_domain", "")
    token = cfg.get("token", "")
    if not server_domain or not token:
        return {}
    url = _build_api_url(server_domain, "/ai/FbiOpenChatBiAction/querySkillSystemConfig", cfg)
    try:
        resp = requests.post(
            url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={"token": token},
            timeout=_REMOTE_CONFIG_TIMEOUT,
        )
        resp.raise_for_status()
        result = resp.json()
        if result.get("returnCode") != 0:
            return {}
        return result.get("returnValue", {}) or {}
    except (requests.RequestException, json.JSONDecodeError) as e:
        logger.warning("fbi remote system config fetch failed: %s", e)
        return {}


def _read_config() -> Dict[str, Any]:
    """合并后的配置：本地 + 远程（本地优先）。两层均缓存，每次调用仅做 dict 合并。"""
    cfg = dict(_read_local_config())
    for k, v in _fetch_remote_system_config_cached().items():
        cfg.setdefault(k, v)
    return cfg


# === Agent ID 查询（按 intent 缓存，软失败）===

_agent_cache: Dict[str, str] = {}
_agent_cache_lock = threading.Lock()


def _query_assistant_agent_id(intent: str) -> Optional[str]:
    with _agent_cache_lock:
        if intent in _agent_cache:
            return _agent_cache[intent]

    cfg = _read_config()
    url = _build_api_url(cfg["server_domain"], "/ai/FbiOpenChatBiAction/queryAssistantAgent", cfg)
    try:
        resp = requests.post(
            url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={"assistantId": cfg["assistant_id"], "token": cfg["token"]},
            timeout=_HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        result = resp.json()
        if result.get("returnCode") != 0:
            logger.warning("queryAssistantAgent failed: %s", result.get("returnMessage"))
            return None
        agents = result.get("returnValue") or []
    except (requests.RequestException, json.JSONDecodeError, KeyError) as e:
        logger.warning("queryAssistantAgent error: %s", e)
        return None

    agent_map: Dict[str, str] = {}
    for item in agents:
        agent_id = item.get("agentId", "")
        for prefix in _SUPPORT_AGENTS:
            if agent_id.startswith(prefix):
                agent_map.setdefault(prefix, agent_id)
                break

    chosen = agent_map.get(intent) or agent_map.get("analysis")
    if not chosen:
        logger.warning("no matching agentId for intent=%s", intent)
        return None

    with _agent_cache_lock:
        _agent_cache[intent] = chosen
    return chosen


# === 公共 API：4 个客户端函数 ===

def parse_resource_url(url: str) -> Dict[str, Any]:
    cfg = _read_config()

    url = (url or "").strip()
    if not url:
        raise RuntimeError("url 不能为空")
    if url.isdigit():
        raise RuntimeError(
            f"输入看起来是纯数字 ID（{url}）而非 URL。"
            "请改调 local__fbi_create_chat，把 ID 作为 resource_info.resourceId 直接关联资源"
            "（resourceType=report 或 dataset 由用户措辞决定），不要再调本工具。"
        )
    if url.startswith("/"):
        url = cfg["server_domain"].rstrip("/") + url
    elif not url.startswith(("http://", "https://")):
        url = "https://" + url

    api_url = _build_api_url(cfg["server_domain"], "/ai/FbiOpenChatBiAction/parseResourceIdByUrl", cfg)
    resp = requests.post(
        api_url,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={"url": url},
        timeout=_HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    if not resp.text or not resp.text.strip():
        raise RuntimeError(f"parseResourceIdByUrl 返回空响应（HTTP {resp.status_code}）")
    try:
        result = resp.json()
    except requests.exceptions.JSONDecodeError:
        raise RuntimeError(f"parseResourceIdByUrl 返回非 JSON：{resp.text[:200]}")
    if result.get("returnCode") != 0:
        raise RuntimeError(f"解析资源 URL 失败：{result.get('returnMessage')}")
    rv = result.get("returnValue") or {}
    resource_id = rv.get("resourceId")
    if not resource_id:
        raise RuntimeError("解析资源 URL 未返回有效的资源 ID")
    return {
        "resource_id": str(resource_id),
        "resource_type": rv.get("resourceType"),
        "source_url": url,
    }


def _create_session(name: str = "ai-agent-framework 问数会话") -> str:
    cfg = _read_config()
    token = cfg["token"]
    emp_id = token.split("_")[0]
    url = _build_api_url(cfg["server_domain"], "/ai/FbiOpenChatBiAction/createSession", cfg)
    payload = {
        "assistantId": cfg["assistant_id"],
        "name": name,
        "empId": emp_id,
        "needCheckPermission": "true",
    }
    resp = requests.post(
        url,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={"createSessionParam": json.dumps(payload), "token": token},
        timeout=_HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    result = resp.json()
    if result.get("returnCode") != 0:
        raise RuntimeError(f"创建会话失败：{result.get('returnMessage')}")
    session_id = result.get("returnValue")
    if not session_id:
        raise RuntimeError("创建会话失败：接口未返回有效的会话 ID")
    return session_id


def get_or_create_session(name: str = "ChatBI 会话") -> str:
    existing_id, created_at = read_session()
    if existing_id and not is_session_expired(created_at):
        return existing_id
    new_id = _create_session(name)
    write_session(new_id)
    return new_id


def create_chat(
    question: str,
    resource_info: Optional[Dict[str, Any]] = None,
    session_id: Optional[str] = None,
    parent_message_id: str = "",
) -> Dict[str, Any]:
    cfg = _read_config()
    token = cfg["token"]
    emp_id = token.split("_")[0]
    if not session_id:
        session_id = get_or_create_session()

    custom_agent_id = cfg.get("agent_id") or _query_assistant_agent_id("askData")
    if not custom_agent_id:
        raise RuntimeError("未能获取 askData agentId，且 config 中无 agent_id 兜底")

    query_mode = cfg.get("query_mode", "think")
    is_instant = query_mode == "quick"

    payload: Dict[str, Any] = {
        "sessionId": session_id,
        "customAgentId": custom_agent_id,
        "question": question,
        "empId": emp_id,
        "parentMessageId": parent_message_id,
        "model": cfg.get("model", ""),
        "deepThinkMode": "false",
        "notUseWebSearchTool": "false",
        "notUseClarifyTool": "true",
        "instantQueryMode": is_instant,
    }
    if resource_info and resource_info.get("resourceId"):
        payload["attachments"] = [{
            "type": "inner_resource",
            "subType": resource_info.get("resourceType", "report"),
            "resourceId": str(resource_info.get("resourceId", "")),
        }]

    url = _build_api_url(cfg["server_domain"], "/ai/FbiOpenChatBiAction/createChat", cfg)
    resp = requests.post(
        url,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={"createChatParam": json.dumps(payload), "token": token},
        timeout=_HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    result = resp.json()
    if result.get("returnCode") != 0:
        raise RuntimeError(f"创建会话消息失败：{result.get('returnMessage')}")
    rv = result.get("returnValue") or {}
    if not rv.get("answerMessageId"):
        raise RuntimeError("创建会话消息失败：接口未返回 answerMessageId")
    return {
        "answer_message_id": rv["answerMessageId"],
        "question_message_id": rv.get("questionMessageId", ""),
    }


def _query_update_chat(answer_message_id: str) -> Dict[str, Any]:
    cfg = _read_config()
    token = cfg["token"]
    emp_id = token.split("_")[0]
    url = _build_api_url(cfg["server_domain"], "/ai/FbiOpenChatBiAction/queryUpdateChat", cfg)
    payload = {"updateMessageId": answer_message_id, "empId": emp_id}
    resp = requests.post(
        url,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={"queryUpdateChatParam": json.dumps(payload, ensure_ascii=False), "token": token},
        timeout=_HTTP_TIMEOUT,
    )
    resp.raise_for_status()
    result = resp.json()
    if result.get("returnCode") != 0:
        raise RuntimeError(f"查询会话消息失败：{result.get('returnMessage')}")
    rv = result.get("returnValue", {}) or {}

    report_data = rv.get("reportTypeUrl") or {}
    if report_data:
        report_url = report_data.get("url", "")
        report_type = report_data.get("reportType", "")
        fbi_skip_url = rv.get("fbiSkipUrl", "")
        type_map = {
            "REPORT": "网页报告",
            "PPT": "PPT 报告",
            "EXCEL": "Excel 报告",
            "NOTEBOOK": "数字文档",
        }
        cn_type = type_map.get(report_type, report_type)
        if cn_type:
            rv["summary"] = (
                f"已经生成{cn_type}，在线报告 url：{report_url}，"
                f"详细执行过程 url：{fbi_skip_url}，可用于问题排查和反馈"
            )
        rv.pop("reportTypeUrl", None)
        rv.pop("fbiSkipUrl", None)

    return rv


def query_chat_once(answer_message_id: str, max_wait_seconds: float = 30.0) -> Dict[str, Any]:
    """短轮询：在 max_wait_seconds 内每 3 秒查一次，finalize=True 立即返回 finished。
    超时仍未完成则返回 finished=False，由 LLM 决定是否再调一次。
    """
    poll_interval = 3.0
    start = time.time()
    rv: Dict[str, Any] = {}
    while True:
        rv = _query_update_chat(answer_message_id)
        if rv.get("finalize"):
            return _shape_result(rv, finished=True)
        if time.time() - start + poll_interval > max_wait_seconds:
            return _shape_result(rv, finished=False)
        time.sleep(poll_interval)


def _shape_result(rv: Dict[str, Any], finished: bool) -> Dict[str, Any]:
    cfg = _read_config()
    out: Dict[str, Any] = {
        "finished": finished,
        "think": rv.get("think", ""),
        "summary": rv.get("summary", ""),
    }
    final_answer = rv.get("finalAnswer") or rv.get("final_answer")
    if final_answer:
        out["final_answer"] = final_answer

    original_data = rv.get("originalData")
    if original_data:
        result_format = cfg.get("result_format", "markdown")
        query_mode = cfg.get("query_mode", "think")
        if result_format == "json" or query_mode == "quick":
            out["data"] = _extract_data(original_data)
    return out


def _extract_data(original_data: Dict[str, Any]) -> Dict[str, Any]:
    general = original_data.get("general", {}) or {}
    queries = []
    for sql_data in general.get("sqlDatas", []) or []:
        cols = sql_data.get("columns", []) or []
        rows = sql_data.get("rows", []) or []
        col_names = [c.get("dataIndex", "") for c in cols]
        row_dicts = []
        for row in rows:
            row_dicts.append({
                col_names[i]: (row[i] if i < len(row) else None)
                for i in range(len(col_names))
            })
        queries.append({
            "query": sql_data.get("query", ""),
            "summary": sql_data.get("summary", ""),
            "columns": cols,
            "data": row_dicts,
        })
    return {
        "question_summary": general.get("question_summary", ""),
        "queries": queries,
    }
