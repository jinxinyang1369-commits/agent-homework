import asyncio
from typing import Any, Awaitable, Callable, Dict, List, Optional, TypeVar

from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionMessage

from app.config.settings import settings

T = TypeVar("T")


class LLMClient:
    """对 AsyncOpenAI 的轻量封装：异步 + 指数退避重试 + 超时。"""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: int = settings.API_TIMEOUT,
        max_retries: int = settings.LLM_MAX_RETRIES,
        retry_interval: int = settings.LLM_RETRY_INTERVAL,
    ):
        self.client = AsyncOpenAI(
            api_key=api_key or settings.API_KEY,
            base_url=base_url or settings.BASE_URL or None,
            timeout=timeout,
        )
        self.model = model or settings.MODEL_NAME
        self.timeout = timeout
        self.max_retries = max(1, max_retries)
        self.retry_interval = retry_interval

    async def _with_retry(self, fn: Callable[[], Awaitable[T]]) -> T:
        last_err: Optional[BaseException] = None
        for attempt in range(self.max_retries):
            try:
                return await asyncio.wait_for(fn(), timeout=self.timeout)
            except Exception as e:
                last_err = e
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(self.retry_interval * (2 ** attempt))
        assert last_err is not None
        raise last_err

    async def achat_raw(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: str = "auto",
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
    ) -> ChatCompletionMessage:
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice

        resp = await self._with_retry(
            lambda: self.client.chat.completions.create(**kwargs)
        )
        return resp.choices[0].message

    async def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: Optional[int] = None,
    ) -> str:
        msg = await self.achat_raw(
            messages, temperature=temperature, max_tokens=max_tokens
        )
        return (msg.content or "").strip()
