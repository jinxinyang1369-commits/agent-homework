"""fbi-ask-data 本地工具注册。

每个工具：
- 用 @default_registry.register 装饰，命名前缀 local__ 对齐 self_intro。
- 失败时返回 JSON 字符串 {"error": "..."} 而非抛异常（异常被框架转成 [local tool error]，
  语义信息会丢）。
- 返回值统一为 JSON 字符串（LocalToolRegistry 约定）。
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Optional

from app.core.tools.fbi_ask_data import client
from app.core.tools.registry import default_registry

logger = logging.getLogger(__name__)


def _ok(payload: Dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


def _err(msg: str) -> str:
    return json.dumps({"error": msg}, ensure_ascii=False)


@default_registry.register(
    name="local__fbi_parse_resource_url",
    description=(
        "解析 FBI 资源 URL（报表或数据集），拿到 resource_id 和 resource_type。"
        "⚠️ 仅当用户**原文给出完整 URL**（http:// 或 https:// 开头）时调用；"
        "用户只给数字 ID（如「id 是 1673453 的报表」）时**不要调本工具**、也不要凭空编 URL，"
        "直接把该 ID 作为 resource_info.resourceId 传给 local__fbi_create_chat 即可"
        "（resourceType=report 或 dataset 由用户措辞决定）。"
        "返回 {resource_id, resource_type, source_url}。"
    ),
    schema={
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "FBI 资源页面 URL"},
        },
        "required": ["url"],
    },
)
def local__fbi_parse_resource_url(url: str) -> str:
    logger.info("tool invoked: local__fbi_parse_resource_url(%s)", url)
    try:
        return _ok(client.parse_resource_url(url))
    except Exception as e:
        logger.exception("local__fbi_parse_resource_url failed")
        return _err(f"{type(e).__name__}: {e}")


@default_registry.register(
    name="local__fbi_get_or_create_session",
    description=(
        "获取或创建 ChatBI 会话 ID。一般无需主动调用 —— local__fbi_create_chat 内部会自动管理；"
        "仅当需要显式新建/复用会话或排查问题时使用。返回 {session_id}。"
    ),
    schema={
        "type": "object",
        "properties": {
            "session_name": {"type": "string", "description": "会话名（可选）"},
        },
    },
)
def local__fbi_get_or_create_session(session_name: str = "ChatBI 会话") -> str:
    logger.info("tool invoked: local__fbi_get_or_create_session(%s)", session_name)
    try:
        return _ok({"session_id": client.get_or_create_session(session_name)})
    except Exception as e:
        logger.exception("local__fbi_get_or_create_session failed")
        return _err(f"{type(e).__name__}: {e}")


@default_registry.register(
    name="local__fbi_create_chat",
    description=(
        "向 ChatBI 提交问数问题，立即返回 answer_message_id（不等结果）。"
        "调用后必须用返回的 answer_message_id 调 local__fbi_query_chat_result 反复轮询，直到 finished=true。"
        "提问范式：【时间范围】内，【筛选条件】下，【指标】按【聚合方式】统计，按【分组维度】展示，【对比方式】，【排序/TopN】。"
        "若用 local__fbi_parse_resource_url 拿到了 resource_id，请通过 resource_info 关联，命中率显著更高。"
        "返回 {answer_message_id, question_message_id}。"
    ),
    schema={
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "问数问题，按提问范式组织效果最佳",
            },
            "resource_info": {
                "type": "object",
                "description": "关联的报表/数据集（可选）",
                "properties": {
                    "resourceId": {"type": "string"},
                    "resourceType": {
                        "type": "string",
                        "enum": ["report", "dataset"],
                    },
                },
            },
        },
        "required": ["question"],
    },
)
def local__fbi_create_chat(
    question: str,
    resource_info: Optional[Dict[str, Any]] = None,
) -> str:
    logger.info(
        "tool invoked: local__fbi_create_chat(q=%r, resource=%s)",
        question, resource_info,
    )
    try:
        return _ok(client.create_chat(question, resource_info=resource_info))
    except Exception as e:
        logger.exception("local__fbi_create_chat failed")
        return _err(f"{type(e).__name__}: {e}")


@default_registry.register(
    name="local__fbi_query_chat_result",
    description=(
        "短轮询 ChatBI 异步任务结果，最多等待 30 秒后返回当前状态。"
        "返回 {finished, think, summary, final_answer?, data?}：finished=true 表示任务完成；"
        "finished=false 表示还在跑，需要再次调用本工具继续轮询，直到 finished=true（或多次 false 后判定超时）。"
        "正常问数耗时 30 秒~3 分钟，预期调用 1~6 次。连续 30 次仍未 finished 视为超时。"
    ),
    schema={
        "type": "object",
        "properties": {
            "answer_message_id": {
                "type": "string",
                "description": "local__fbi_create_chat 返回的 answer_message_id",
            },
        },
        "required": ["answer_message_id"],
    },
)
def local__fbi_query_chat_result(answer_message_id: str) -> str:
    logger.info("tool invoked: local__fbi_query_chat_result(%s)", answer_message_id)
    try:
        return _ok(client.query_chat_once(answer_message_id))
    except Exception as e:
        logger.exception("local__fbi_query_chat_result failed")
        return _err(f"{type(e).__name__}: {e}")
