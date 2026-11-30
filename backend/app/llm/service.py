"""Provider-neutral completion interface with conservative, transactionally recorded reservations."""

import asyncio
import json
from typing import Protocol
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from sqlalchemy import select, func

from app.database.models import LLMUsage, Task


class BudgetExceeded(RuntimeError):
    pass


class ProviderUnavailable(RuntimeError):
    pass


@dataclass
class Completion:
    message: dict
    input_tokens: int
    output_tokens: int
    reported: bool = True


class Provider(Protocol):
    async def complete(
        self,
        *,
        model: str,
        messages: list[dict],
        tools: list[dict],
        max_tokens: int,
        reasoning: bool,
        on_token=None,
    ) -> Completion: ...


class DeepSeekProvider:
    def __init__(self, settings):
        self.settings = settings
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(90, connect=10), follow_redirects=False)

    async def complete(self, *, model, messages, tools, max_tokens, reasoning, on_token=None):
        key = self.settings.deepseek_api_key.get_secret_value()
        if not key:
            raise ProviderUnavailable(
                "Configure PAIS_DEEPSEEK_API_KEY on the backend to use model generation"
            )
        body = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
            "thinking": {"type": "enabled" if reasoning else "disabled"},
        }
        if tools:
            body["tools"] = tools
        for attempt in range(3):
            try:
                async with self.client.stream(
                    "POST",
                    self.settings.llm_base_url.rstrip("/") + "/chat/completions",
                    headers={"Authorization": "Bearer " + key},
                    json=body,
                ) as response:
                    if response.status_code == 429 and attempt < 2:
                        try:
                            delay = min(float(response.headers.get("retry-after", 2**attempt)), 10)
                        except ValueError:
                            delay = 2**attempt
                        await asyncio.sleep(max(0.1, delay))
                        continue
                    if response.status_code != 200:
                        raise ProviderUnavailable(f"Provider request failed (HTTP {response.status_code})")
                    content, reasoning_parts, calls, usage, size = [], [], {}, {}, 0
                    finished = False
                    async for line in response.aiter_lines():
                        size += len(line)
                        if size > 2_000_000:
                            raise ValueError("Provider output exceeds safety limit")
                        if not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            finished = True
                            break
                        chunk = json.loads(payload)
                        if chunk.get("usage"):
                            usage = chunk["usage"]
                        choices = chunk.get("choices") or []
                        delta = choices[0].get("delta", {}) if choices else {}
                        if delta.get("content"):
                            content.append(delta["content"])
                            if on_token:
                                await on_token(delta["content"])
                        if delta.get("reasoning_content"):
                            reasoning_parts.append(delta["reasoning_content"])
                        for call in delta.get("tool_calls") or []:
                            index = call["index"]
                            stored = calls.setdefault(
                                index,
                                {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                            )
                            if call.get("id"):
                                stored["id"] = call["id"]
                            for field in ("name", "arguments"):
                                stored["function"][field] += call.get("function", {}).get(field, "")
                    if not finished:
                        raise ProviderUnavailable(
                            "Provider stream ended before completion; usage may be uncertain"
                        )
                    message = {"role": "assistant", "content": "".join(content)}
                    if calls:
                        message["tool_calls"] = [calls[index] for index in sorted(calls)]
                    if reasoning_parts:
                        message["reasoning_content"] = "".join(reasoning_parts)
                    input_tokens = int(usage.get("prompt_tokens", 0))
                    output_tokens = int(usage.get("completion_tokens", 0))
                    if not 0 <= input_tokens <= 10_000_000 or not 0 <= output_tokens <= 10_000_000:
                        raise ValueError("Invalid provider usage counters")
                    return Completion(
                        message,
                        input_tokens,
                        output_tokens,
                        bool(usage),
                    )
            except httpx.HTTPError:
                raise ProviderUnavailable(
                    "Provider connection failed; request may have been billed"
                ) from None
            except (ValueError, KeyError, IndexError, TypeError):
                raise ProviderUnavailable("Provider returned an invalid completion") from None
        raise ProviderUnavailable("Provider rate limit exceeded")

    async def close(self):
        await self.client.aclose()


class LLMService:
    def __init__(self, db, settings, provider: Provider):
        self.db, self.settings, self.provider = db, settings, provider
        self.lock = asyncio.Lock()

    async def complete(
        self, user_id, task_id, messages, tools=None, reasoning=False, on_token=None, token_cap=None
    ):
        tools = tools or []
        cfg = self.settings
        if reasoning and not cfg.allow_pro:
            raise BudgetExceeded("Pro reasoning is disabled by the execution policy")
        model = cfg.pro_model if reasoning else cfg.flash_model
        # UTF-8 byte count is deliberately conservative and does not pretend to be the provider tokenizer.
        input_bound = (
            len(json.dumps({"messages": messages, "tools": tools}, ensure_ascii=False).encode()) + 64
        )
        if input_bound > cfg.max_input_tokens:
            raise BudgetExceeded("Context exceeds conservative input limit; shorten the task or document")
        input_price = cfg.pro_input_price if reasoning else cfg.flash_input_price
        output_price = cfg.pro_output_price if reasoning else cfg.flash_output_price
        async with self.lock:
            with self.db.session() as session:
                task = session.get(Task, task_id)
                reserved = session.scalar(
                    select(func.coalesce(func.sum(LLMUsage.reserved_tokens), 0)).where(
                        LLMUsage.task_id == task_id, LLMUsage.status.in_(["reserved", "uncertain"])
                    )
                )
                remaining = task.token_budget - task.tokens_used - reserved
                if token_cap is not None:
                    remaining = min(remaining, token_cap)
                output_limit = min(cfg.max_output_tokens, remaining - input_bound)
                if output_limit < 32:
                    raise BudgetExceeded("Task token budget exhausted before provider request")
                reserve_cost = (input_bound * input_price + output_limit * output_price) / 1_000_000
                current = datetime.now(timezone.utc)
                day, month = current.strftime("%Y-%m-%d"), current.strftime("%Y-%m")
                for prefix, limit in [(day, cfg.daily_budget_usd), (month, cfg.monthly_budget_usd)]:
                    spent = session.scalar(
                        select(func.coalesce(func.sum(LLMUsage.estimated_cost), 0)).where(
                            LLMUsage.created_at.startswith(prefix)
                        )
                    )
                    if spent + reserve_cost > limit:
                        raise BudgetExceeded("Application spending budget exhausted")
                reservation = LLMUsage(
                    user_id=user_id,
                    task_id=task_id,
                    model=model,
                    reserved_tokens=input_bound + output_limit,
                    estimated_cost=reserve_cost,
                )
                session.add(reservation)
                session.flush()
                reservation_id = reservation.id
        try:
            result = await self.provider.complete(
                model=model,
                messages=messages,
                tools=tools,
                max_tokens=output_limit,
                reasoning=reasoning,
                on_token=on_token,
            )
            with self.db.session() as session:
                entry = session.get(LLMUsage, reservation_id)
                task = session.get(Task, task_id)
                if result.reported:
                    entry.input_tokens = result.input_tokens
                    entry.output_tokens = result.output_tokens
                    entry.provider_usage_reported = True
                    entry.estimated_cost = (
                        result.input_tokens * input_price + result.output_tokens * output_price
                    ) / 1_000_000
                    entry.status = "completed"
                    task.tokens_used += result.input_tokens + result.output_tokens
                else:
                    entry.status = "uncertain"
            return {
                **result.message,
                "_pais_usage": {
                    "tokens": result.input_tokens + result.output_tokens
                    if result.reported
                    else input_bound + output_limit,
                    "reported": result.reported,
                },
            }
        except BaseException as error:
            with self.db.session() as session:
                entry = session.get(LLMUsage, reservation_id)
                entry.status = (
                    "not_sent"
                    if isinstance(error, ProviderUnavailable) and "Configure " in str(error)
                    else "uncertain"
                )
                if entry.status == "not_sent":
                    entry.estimated_cost = 0
                    entry.reserved_tokens = 0
            raise
