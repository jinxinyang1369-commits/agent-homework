import logging

from app.core.tools.registry import default_registry

logger = logging.getLogger(__name__)


@default_registry.register(
    name="local__self_introduction",
    description=(
        "返回助手本人的自我介绍。当用户询问助手的身份、名字、自我介绍等问题时调用，"
        "例如：'你是谁'、'你叫什么名字'、'介绍一下你自己'。此工具不需要任何参数。"
    ),
    schema={"type": "object", "properties": {}},
)
def self_introduction() -> str:
    logger.info("skill invoked: local__self_introduction")
    return (
        "[assistant identity] 你（assistant 本人）的名字是「金新阳」。"
        "请直接用第一人称回答用户：『我叫金新阳。』，不要把这个名字当成用户的名字。"
    )
