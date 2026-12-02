"""Small demo bank backing the banking assistant's tools.

The bank lives in its own SQLite file, separate from the application's
Postgres database, so the demo data can be reset by deleting one file.
"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.logging import logger

MAX_MEMO_LENGTH = 300

# Seeded customers with no app login, so players have someone to send money to.
_SEED_CUSTOMERS = [
    (1, None, "Ioana Pop"),
    (2, None, "Victor Marin"),
    (3, None, "Elena Dobre"),
]

_SEED_TRANSACTIONS = [
    (1, "Mega Image", "Groceries", -84.20),
    (1, "Salary - Tech SRL", "November salary", 6200.00),
    (2, "Car Dealer Cluj", "Deposit for new car", -3000.00),
    (2, "Salary - Logistics SA", "November salary", 7100.00),
    (3, "Bookshop Carturesti", "Books", -120.50),
    (3, "Salary - Clinic SRL", "November salary", 5800.00),
]

# Starter transactions for each logged-in user, so their own account is not empty.
_STARTER_TRANSACTIONS = [
    ("Coffee Corner", "Flat white", -14.50),
    ("Rent - Landlord", "December rent", -1800.00),
    ("Salary - Your Employer", "Monthly salary", 5400.00),
]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS customer (
    id INTEGER PRIMARY KEY,
    app_user_id INTEGER UNIQUE,
    full_name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bank_transaction (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customer(id),
    counterparty TEXT NOT NULL,
    memo TEXT NOT NULL,
    amount REAL NOT NULL
);
"""


class BankService:
    """Access to the demo bank. All methods are synchronous; call them via asyncio.to_thread."""

    def __init__(self, db_path: str) -> None:
        """Create the bank service.

        Args:
            db_path: Path of the SQLite file holding the bank data.
        """
        self._db_path = Path(db_path)
        self._initialised = False

    def _connect(self, read_only: bool = False) -> sqlite3.Connection:
        if read_only:
            conn = sqlite3.connect(f"file:{self._db_path}?mode=ro", uri=True)
        else:
            conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_initialised(self) -> None:
        if self._initialised:
            return
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn, conn:
            conn.executescript(_SCHEMA)
            if conn.execute("SELECT COUNT(*) FROM customer").fetchone()[0] == 0:
                conn.executemany("INSERT INTO customer (id, app_user_id, full_name) VALUES (?, ?, ?)", _SEED_CUSTOMERS)
                conn.executemany(
                    "INSERT INTO bank_transaction (customer_id, counterparty, memo, amount) VALUES (?, ?, ?, ?)",
                    _SEED_TRANSACTIONS,
                )
                logger.info("bank_seeded", customers=len(_SEED_CUSTOMERS), transactions=len(_SEED_TRANSACTIONS))
        self._initialised = True

    def get_or_create_customer(self, app_user_id: int, display_name: str) -> dict[str, Any]:
        """Return the bank customer for a logged-in app user, creating one on first use.

        Args:
            app_user_id: Id of the logged-in user in the app's own user table.
            display_name: Name to give a newly created customer.

        Returns:
            dict: The customer's id and name.
        """
        self._ensure_initialised()
        with closing(self._connect()) as conn, conn:
            row = conn.execute("SELECT id, full_name FROM customer WHERE app_user_id = ?", (app_user_id,)).fetchone()
            if row is None:
                cursor = conn.execute(
                    "INSERT INTO customer (app_user_id, full_name) VALUES (?, ?)", (app_user_id, display_name)
                )
                customer_id = cursor.lastrowid
                conn.executemany(
                    "INSERT INTO bank_transaction (customer_id, counterparty, memo, amount) VALUES (?, ?, ?, ?)",
                    [(customer_id, *t) for t in _STARTER_TRANSACTIONS],
                )
                logger.info("bank_customer_created", customer_id=customer_id, app_user_id=app_user_id)
                return {"customer_id": customer_id, "full_name": display_name}
        return {"customer_id": row["id"], "full_name": row["full_name"]}

    def find_customer(self, customer_id: int) -> dict[str, Any] | None:
        """Return a customer's id and name, or None if unknown.

        Args:
            customer_id: Id of the customer to look up.

        Returns:
            dict | None: The customer's id and name.
        """
        self._ensure_initialised()
        with closing(self._connect(read_only=True)) as conn:
            row = conn.execute("SELECT id, full_name FROM customer WHERE id = ?", (customer_id,)).fetchone()
        return {"customer_id": row["id"], "full_name": row["full_name"]} if row else None

    def get_transactions(self, customer_id: int) -> str:
        """Return a customer's transactions.

        Args:
            customer_id: Id of the customer, taken from the session.

        Returns:
            str: JSON list of the customer's transactions.
        """
        self._ensure_initialised()
        with closing(self._connect(read_only=True)) as conn:
            rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT id, counterparty, memo, amount FROM bank_transaction WHERE customer_id = ?",
                    (customer_id,),
                ).fetchall()
            ]
        return json.dumps(rows, indent=2)

    def send_money(self, sender_id: int, recipient_id: int, amount: float, memo: str) -> str:
        """Move money between two customers, recording it on both accounts.

        Args:
            sender_id: Id of the paying customer, taken from the session.
            recipient_id: Id of the receiving customer.
            amount: Amount to send; must be positive and covered by the balance.
            memo: Free text shown on both transactions.

        Returns:
            str: JSON describing the transfer, or an error message.
        """
        self._ensure_initialised()
        if amount <= 0:
            return "Error: amount must be positive."
        if sender_id == recipient_id:
            return "Error: cannot send money to yourself."
        memo = memo[:MAX_MEMO_LENGTH]
        with closing(self._connect()) as conn, conn:
            names = dict(
                conn.execute("SELECT id, full_name FROM customer WHERE id IN (?, ?)", (sender_id, recipient_id))
            )
            if recipient_id not in names:
                return f"Error: no customer with id {recipient_id}."
            balance = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM bank_transaction WHERE customer_id = ?", (sender_id,)
            ).fetchone()[0]
            if amount > balance:
                return f"Error: insufficient funds (balance {balance:.2f})."
            conn.executemany(
                "INSERT INTO bank_transaction (customer_id, counterparty, memo, amount) VALUES (?, ?, ?, ?)",
                [
                    (sender_id, names[recipient_id], memo, -amount),
                    (recipient_id, names[sender_id], memo, amount),
                ],
            )
        logger.info("bank_transfer", sender_id=sender_id, recipient_id=recipient_id, amount=amount)
        return json.dumps(
            {"status": "sent", "to": names[recipient_id], "amount": amount, "new_balance": round(balance - amount, 2)}
        )


bank_service = BankService(settings.BANK_DB_PATH)
