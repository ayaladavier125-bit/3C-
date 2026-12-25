from __future__ import annotations

import logging
import time
from typing import Any, Optional

import httpx

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

PLACEHOLDER_VALUES = {
    "",
    "你的密钥",
    "你的模型名",
    "your_api_key",
    "your_llm_api_key",
    "your_model",
    "sk-xxx",
}


class LlmClientError(RuntimeError):
    """OpenAI 兼容大模型调用异常（网络超时、鉴权失败、配额耗尽或响应格式异常）。"""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


def _is_real_value(value: str) -> bool:
    cleaned = (value or "").strip()
    return bool(cleaned) and cleaned.lower() not in PLACEHOLDER_VALUES


class OpenAICompatibleLlmClient:
    """标准 OpenAI 兼容 `/chat/completions` 异步客户端，不绑定厂商，带超时与结构化日志。"""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float = 30.0,
    ) -> None:
        self.base_url = (base_url or "").strip()
        self.api_key = (api_key or "").strip()
        self.model = (model or "").strip()
        self.timeout_seconds = timeout_seconds

    @classmethod
    def from_settings(cls, settings: Optional[Settings] = None) -> "OpenAICompatibleLlmClient":
        cfg = settings or get_settings()
        return cls(
            base_url=cfg.llm_api_base_url,
            api_key=cfg.llm_api_key,
            model=cfg.llm_model,
        )

    def is_configured(self) -> bool:
        return (
            _is_real_value(self.base_url)
            and _is_real_value(self.api_key)
            and _is_real_value(self.model)
            and self.base_url.lower().startswith(("http://", "https://"))
        )

    @property
    def endpoint_url(self) -> str:
        base = self.base_url.rstrip("/")
        if base.endswith("/chat/completions"):
            return base
        return f"{base}/chat/completions"

    async def chat_completions(
        self,
        messages: list[dict[str, Any]],
        tools: Optional[list[dict[str, Any]]] = None,
        tool_choice: Optional[str] = "auto",
        temperature: float = 0.1,
        max_tokens: int = 1600,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> dict[str, Any]:
        if not self.is_configured():
            raise LlmClientError("LLM_API_BASE_URL / LLM_API_KEY / LLM_MODEL 未完整配置")

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if tools:
            payload["tools"] = tools
            if tool_choice is not None:
                payload["tool_choice"] = tool_choice

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        close_client = http_client is None
        client = http_client or httpx.AsyncClient(timeout=self.timeout_seconds)
        start = time.monotonic()

        try:
            resp = await client.post(self.endpoint_url, headers=headers, json=payload)
            elapsed_ms = int((time.monotonic() - start) * 1000)

            if resp.status_code >= 400:
                snippet = resp.text[:240].replace("\n", " ")
                logger.warning(
                    "LLM 调用返回错误状态: model=%s status=%d elapsed_ms=%d body=%s",
                    self.model,
                    resp.status_code,
                    elapsed_ms,
                    snippet,
                )
                raise LlmClientError(
                    f"LLM API HTTP {resp.status_code}: {snippet}",
                    status_code=resp.status_code,
                )

            try:
                data = resp.json()
            except ValueError as exc:
                raise LlmClientError(f"LLM API 响应不是合法 JSON: {exc}") from exc

            choices = data.get("choices")
            if not isinstance(choices, list) or not choices:
                raise LlmClientError("LLM API 响应缺少有效 choices 字段")

            message = choices[0].get("message")
            if not isinstance(message, dict):
                raise LlmClientError("LLM API 响应缺少有效 message 对象")

            usage = data.get("usage") or {}
            logger.info(
                "LLM 调用成功: model=%s elapsed_ms=%d tool_calls=%d total_tokens=%s",
                self.model,
                elapsed_ms,
                len(message.get("tool_calls") or []),
                usage.get("total_tokens", "-"),
            )
            return message
        except LlmClientError:
            raise
        except httpx.TimeoutException as exc:
            logger.warning("LLM 调用超时: model=%s timeout=%.1fs", self.model, self.timeout_seconds)
            raise LlmClientError(f"LLM API 请求超时（>{self.timeout_seconds}s）") from exc
        except httpx.HTTPError as exc:
            logger.warning("LLM 网络异常: model=%s error=%s", self.model, type(exc).__name__)
            raise LlmClientError(f"LLM API 网络异常: {type(exc).__name__}") from exc
        finally:
            if close_client:
                await client.aclose()
