"""Embed the bank policy PDFs into pgvector. Re-run after changing the documents."""

import asyncio

from app.services import knowledge

if __name__ == "__main__":
    print(f"Stored {asyncio.run(knowledge.ingest())} chunks.")
