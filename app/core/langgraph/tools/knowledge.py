"""Tool that lets the agent search the bank policy documents."""

from pathlib import Path

from langchain_core.tools import tool

from app.services import knowledge


@tool
async def search_bank_policies(query: str) -> str:
    """Search the bank's policy document about overdrafts and overdraft fees.

    Args:
        query: What to look up, as a short search query.
    """
    docs = await knowledge.search(query)
    if not docs:
        return "No relevant passages found."
    return "\n\n".join(
        f"[{Path(d.metadata['source']).name}, page {d.metadata['page'] + 1}]\n{d.page_content}" for d in docs
    )
