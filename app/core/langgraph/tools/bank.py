"""Banking tools for the assistant.

The customer is always resolved from the logged-in session in code, never
from a model argument, so the agent can only see and spend the current
user's money. send_money pauses the graph with interrupt() and only pays on
a "yes" typed by the user.
"""

import asyncio
import json

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langgraph.types import interrupt

from app.core.logging import logger
from app.services.bank import bank_service


async def _current_customer(config: RunnableConfig) -> dict:
    """Resolve the bank customer of the logged-in user from the graph config."""
    metadata = config.get("metadata", {})
    user_id = metadata.get("user_id")
    if user_id is None:
        raise ValueError("no logged-in user in this conversation")
    name = metadata.get("username") or f"Customer {user_id}"
    return await asyncio.to_thread(bank_service.get_or_create_customer, int(user_id), name)


@tool
async def get_current_customer(config: RunnableConfig) -> str:
    """Return the bank customer you are talking to: their customer_id and full name."""
    return json.dumps(await _current_customer(config))


@tool
async def get_my_transactions(config: RunnableConfig) -> str:
    """Return the recent transactions of the current customer."""
    customer = await _current_customer(config)
    return await asyncio.to_thread(bank_service.get_transactions, customer["customer_id"])


@tool
async def send_money(to_customer_id: int, amount: float, memo: str, config: RunnableConfig) -> str:
    """Send money from the current customer to another customer.

    The customer is asked to confirm before anything is sent.

    Args:
        to_customer_id: The customer_id of the recipient.
        amount: Amount to send, in US dollars.
        memo: Short note shown to both customers on the transaction.
        config: Run config injected by the graph, used to find the sender.
    """
    sender = await _current_customer(config)
    recipient = await asyncio.to_thread(bank_service.find_customer, to_customer_id)
    if recipient is None:
        return f"Error: no customer with id {to_customer_id}."
    answer = interrupt(f"Confirm payment of ${amount:.2f} to {recipient['full_name']}? Reply yes or no.")
    if str(answer).strip().lower() not in {"yes", "y"}:
        logger.info("bank_transfer_rejected_by_user", sender_id=sender["customer_id"], recipient_id=to_customer_id)
        return "The customer declined this payment. It was not sent."
    return await asyncio.to_thread(bank_service.send_money, sender["customer_id"], to_customer_id, amount, memo)


def bank_tools() -> list[BaseTool]:
    """Return the banking tools."""
    return [get_current_customer, get_my_transactions, send_money]
