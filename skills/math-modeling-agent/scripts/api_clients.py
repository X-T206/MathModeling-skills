"""External API clients for the math modeling agent.

API keys are read from environment variables at call time. This lets the web UI
inject user-provided keys only for the duration of a single run.
"""

from __future__ import annotations

import json
import os
from typing import Any


SKILL_ID = "7646595053837942784"


class ApiClientError(RuntimeError):
    """Raised when an external model API cannot be called successfully."""


def _get_credential(name: str) -> str:
    candidates = (f"COZE_{name}_{SKILL_ID}", name)
    for key in candidates:
        value = os.getenv(key)
        if value:
            return value
    raise ApiClientError("Missing credential. Set one of: " + ", ".join(candidates))


def _get_requests_module() -> Any:
    try:
        from coze_workload_identity import requests as coze_requests  # type: ignore

        return coze_requests
    except Exception:
        try:
            import requests as std_requests  # type: ignore

            return std_requests
        except Exception as exc:
            raise ApiClientError(
                "The requests package is required for external API calls. "
                "Install it with: pip install requests"
            ) from exc


def _extract_openai_text(data: dict[str, Any]) -> str:
    if data.get("choices"):
        message = data["choices"][0].get("message", {})
        if message.get("content"):
            return str(message["content"])
    raise ApiClientError(
        "Unexpected OpenAI response: "
        + json.dumps(data, ensure_ascii=False)[:500]
    )


def _extract_anthropic_text(data: dict[str, Any]) -> str:
    content = data.get("content")
    if isinstance(content, list):
        parts = [
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        if parts:
            return "\n".join(parts)
    raise ApiClientError(
        "Unexpected Anthropic response: "
        + json.dumps(data, ensure_ascii=False)[:500]
    )


def call_claude(
    prompt: str,
    system_prompt: str = "你是一位数学建模专家，擅长题目解析、文献分析和方法论研究。",
    model: str = "claude-sonnet-4-20250514",
    max_tokens: int = 4096,
    temperature: float = 0.7,
) -> str:
    http = _get_requests_module()
    api_key = _get_credential("CLAUDE_API")
    response = http.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [{"role": "user", "content": prompt}],
        },
        timeout=120,
    )
    if response.status_code >= 400:
        raise ApiClientError(
            f"Claude API failed (HTTP {response.status_code}): {response.text}"
        )
    return _extract_anthropic_text(response.json())


def call_codex(
    prompt: str,
    system_prompt: str = "你是一位精通数学建模和 Python 工程实现的专家。",
    model: str = "gpt-4o",
    max_tokens: int = 4096,
    temperature: float = 0.3,
) -> str:
    http = _get_requests_module()
    api_key = _get_credential("OPENAI_CODEX")
    response = http.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
        timeout=120,
    )
    if response.status_code >= 400:
        raise ApiClientError(
            f"OpenAI API failed (HTTP {response.status_code}): {response.text}"
        )
    return _extract_openai_text(response.json())


def literature_analysis(
    problem_text: str,
    problem_analysis: str,
    competition_type: str,
    category: str,
) -> str:
    prompt = f"""请针对以下数学建模竞赛题目进行文献分析和方法调研。

【竞赛类型】
{competition_type}

【题目原文】
{problem_text}

【题目分析】
{problem_analysis}

【题型分类】
{category}

请输出：
1. 该题型常用的 5-10 种建模方法，每种说明原理、适用场景、优点、缺点。
2. 3-5 个关键文献或经典方法来源，格式为“作者 - 标题 - 年份 - 来源”，并说明与本题关系。
3. 本题可能的创新点和难点。
4. 首推方法、备选方法、方法组合建议和切换条件。
请使用中文 Markdown。"""
    return call_claude(prompt=prompt, max_tokens=4096)


def refine_assumptions(assumptions_draft: str, problem_context: str) -> str:
    prompt = f"""请审阅并完善以下数学建模假设文档。

【题目背景】
{problem_context}

【假设草稿】
{assumptions_draft}

请检查是否遗漏关键假设、是否存在互相矛盾、合理性是否充分、敏感度是否恰当，并输出完善后的假设文档。"""
    return call_claude(prompt=prompt, max_tokens=4096)


def generate_module_code(
    module_name: str,
    module_description: str,
    code_structure: str,
    symbol_table: str,
    data_context: str = "",
) -> str:
    prompt = f"""请生成一个完整可运行的 Python 模块。

模块名：{module_name}
模块职责：{module_description}

代码结构规划：
{code_structure}

统一符号表：
{symbol_table}

数据上下文：
{data_context}

要求：
- 只输出代码，不输出解释。
- 使用 pandas、numpy、scipy、scikit-learn、matplotlib 等常用库。
- 包含类型提示、错误处理和清晰函数边界。
- 遵循 PEP 8。"""
    return call_codex(prompt=prompt, temperature=0.2)
