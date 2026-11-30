import json
import httpx
import pytest
from app.llm.service import DeepSeekProvider, ProviderUnavailable


@pytest.mark.asyncio
async def test_provider_stream_assembles_tool_arguments_and_usage(settings):
    settings.deepseek_api_key = "test-only-key"
    from pydantic import SecretStr

    settings.deepseek_api_key = SecretStr("test-only-key")
    chunks = [
        {"choices": [{"delta": {"reasoning_content": "private hidden reasoning"}}]},
        {"choices": [{"delta": {"content": "Hello "}}]},
        {
            "choices": [
                {
                    "delta": {
                        "content": "world",
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": "call-1",
                                "function": {"name": "memory_search", "arguments": '{"query":'},
                            }
                        ],
                    }
                }
            ]
        },
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": '"backend"}'}}]}}]},
        {"choices": [], "usage": {"prompt_tokens": 23, "completion_tokens": 9}},
    ]
    body = "".join("data: " + json.dumps(c) + "\n\n" for c in chunks) + "data: [DONE]\n\n"
    provider = DeepSeekProvider(settings)
    await provider.client.aclose()
    provider.client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, text=body))
    )
    tokens = []

    async def token(text):
        tokens.append(text)

    result = await provider.complete(
        model="configured-model", messages=[], tools=[], max_tokens=100, reasoning=False, on_token=token
    )
    assert tokens == ["Hello ", "world"]
    assert result.message["tool_calls"][0]["function"]["arguments"] == '{"query":"backend"}'
    assert result.input_tokens == 23 and result.output_tokens == 9
    assert "private" not in "".join(tokens)
    await provider.close()


@pytest.mark.asyncio
async def test_truncated_provider_stream_is_not_success(settings):
    from pydantic import SecretStr

    settings.deepseek_api_key = SecretStr("test-only-key")
    provider = DeepSeekProvider(settings)
    await provider.client.aclose()
    provider.client = httpx.AsyncClient(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, text='data: {"choices": []}\n\n'))
    )
    with pytest.raises(ProviderUnavailable, match="before completion"):
        await provider.complete(
            model="configured-model", messages=[], tools=[], max_tokens=100, reasoning=False
        )
    await provider.close()
