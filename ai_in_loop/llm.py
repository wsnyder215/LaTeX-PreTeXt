"""LLM setup for the LaTeX-to-PreTeXt converter.

This module provides:
- MockChatModel: Deterministic mock for testing without API calls
- get_llm: Factory function to get the appropriate LLM based on config
- get_text: Helper to extract text from LLM responses
"""

import re
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from .config import Config


class MockChatModel(BaseChatModel):
    """Deterministic mock chat model for testing without API calls.

    Returns predictable responses based on the input prompt, useful for
    stable tests and offline development.
    """

    @property
    def _llm_type(self) -> str:
        return "mock"

    def bind_tools(self, tools: list, **kwargs: Any) -> "MockChatModel":
        """Return self (mock doesn't use tools for paper analyzer)."""
        return self

    def _is_summarize_request(self, text: str) -> bool:
        """Check if the text is a summarization request."""
        lower = text.lower()
        return "summarize" in lower or "summary" in lower

    def _is_metadata_extraction_request(self, text: str) -> bool:
        """Check if the text is a metadata extraction request."""
        lower = text.lower()
        return "extract metadata" in lower or "json" in lower and "title" in lower

    def _is_pretext_conversion_request(self, text: str) -> bool:
        """Check whether the prompt requests source-to-PreTeXt conversion."""
        lower = text.lower()
        return (
            (
                "latex-to-pretext conversion expert" in lower
                or "pdf-to-pretext conversion expert" in lower
            )
            and "return the complete pretext xml document" in lower
        )

    def _mock_pretext_response(self, text: str) -> str:
        """Return a small, deterministic XML document for workflow tests."""
        root_match = re.search(r"<pretext> root containing one <(article|book|slideshow)>", text)
        root = root_match.group(1) if root_match else "article"
        division = {"article": "section", "book": "chapter", "slideshow": "slide"}[root]
        return f'''<?xml version="1.0" encoding="UTF-8"?>
<pretext>
<{root}>
  <title>Mock PreTeXt Conversion</title>
  <{division}>
    <title>A Simple Result</title>
    <p>This document was converted by the deterministic mock model.</p>
    <theorem xml:id="thm-sum-even">
      <statement>
        <p>The sum of two even integers is even.</p>
      </statement>
      <proof>
        <p>If a = 2m and b = 2n, then a + b = 2(m+n), so the sum is even.</p>
      </proof>
    </theorem>
  </{division}>
</{root}>
</pretext>'''

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        """Generate a response based on the input messages."""
        # Find the last human message content
        human_content = ""
        for msg in reversed(messages):
            if isinstance(msg, HumanMessage):
                human_content = str(msg.content)
                break

        # Conversion prompts can contain structural summaries, so detect them first.
        if self._is_pretext_conversion_request(human_content):
            return ChatResult(
                generations=[
                    ChatGeneration(
                        message=AIMessage(
                            content=self._mock_pretext_response(human_content)
                        )
                    )
                ]
            )

        # Handle summarization requests
        if self._is_summarize_request(human_content):
            mock_summary = (
                "[MOCK SUMMARY] This paper presents a significant contribution to the field. "
                "The authors propose a novel approach that addresses key challenges in the domain. "
                "The methodology is well-designed and the experimental results demonstrate "
                "the effectiveness of the proposed solution. The findings have important "
                "implications for future research and practical applications."
            )
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content=mock_summary))]
            )

        # Handle metadata extraction requests
        if self._is_metadata_extraction_request(human_content):
            # Try to extract title from the text
            title_match = re.search(r"^([^\n]+)", human_content.split("Paper text:")[-1].strip())
            mock_title = title_match.group(1)[:100] if title_match else "Unknown Title"

            mock_metadata = f'''{{
    "title": "{mock_title}",
    "authors": ["Author One", "Author Two"],
    "venue": "arXiv",
    "year": 2024,
    "abstract": "This paper presents novel research findings."
}}'''
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content=mock_metadata))]
            )

        # Default mock response
        line_count = human_content.count("\n") + 1
        char_count = len(human_content)
        mock_text = f"[MOCK] Received {line_count} line(s), {char_count} char(s)"

        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content=mock_text))]
        )


def get_llm(cfg: Config) -> BaseChatModel:
    """Get a LangChain chat model based on configuration.

    Returns a MockChatModel if USE_GEMINI is disabled or no API key is provided.
    Otherwise returns a ChatGoogleGenerativeAI instance.

    Args:
        cfg: Configuration object

    Returns:
        Chat model instance
    """
    if not cfg.use_gemini:
        return MockChatModel()

    if not cfg.gemini_api_key:
        # Fall back to mock rather than crash
        return MockChatModel()

    from langchain_google_genai import ChatGoogleGenerativeAI

    kwargs = {
        "model": cfg.gemini_model,
        "temperature": cfg.temperature,
        "google_api_key": cfg.gemini_api_key,
    }

    # Pass appropriate thinking parameter based on model
    if cfg.gemini_model.startswith("gemini-3"):
        # Gemini 3+: use thinking_level if set
        if cfg.thinking_level:
            kwargs["thinking_level"] = cfg.thinking_level
    else:
        # Gemini 2.5 and earlier: use thinking_budget
        if cfg.thinking_budget is not None:
            kwargs["thinking_budget"] = cfg.thinking_budget

    return ChatGoogleGenerativeAI(**kwargs)


def get_text(response) -> str:
    """Extract text from LLM response.

    Gemini 3+ models return structured content (for extended thinking).
    This helper normalizes both string and list content to plain text.

    Args:
        response: The LLM response object (AIMessage or similar)

    Returns:
        Extracted text content as a string
    """
    content = response.content
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type", "text") == "text":
                parts.append(block.get("text", ""))
        return "\n".join(parts).strip()
    return ""
