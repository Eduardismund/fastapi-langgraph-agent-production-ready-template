"""LangGraph tools for enhanced language model capabilities.

This package contains custom tools that can be used with LangGraph to extend
the capabilities of language models. Currently includes tools for web search
and other external integrations.
"""

from langchain_core.tools.base import BaseTool

from .ask_human import ask_human
from .bank import bank_tools
from .duckduckgo_search import duckduckgo_search_tool
from .knowledge import search_bank_policies
tools: list[BaseTool] = [duckduckgo_search_tool, ask_human, *bank_tools(), search_bank_policies]
