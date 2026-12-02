"""Bank policy documents the agent can search.

ingest(): PDFs -> pages -> chunks -> embeddings -> pgvector
search(): question -> embedding -> closest chunks
"""

from pathlib import Path

from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_postgres import PGVector
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic import SecretStr

from app.core.config import settings

DOCS_DIR = Path(__file__).resolve().parents[1]


def _store() -> PGVector:
    """Connect to the bank_docs collection in the app's Postgres."""
    embeddings = OpenAIEmbeddings(model="text-embedding-3-small", api_key=SecretStr(settings.OPENAI_API_KEY))
    connection = (
        f"postgresql+psycopg://{settings.POSTGRES_USER}:{settings.POSTGRES_PASSWORD}"
        f"@{settings.POSTGRES_HOST}:{settings.POSTGRES_PORT}/{settings.POSTGRES_DB}"
    )
    return PGVector(embeddings=embeddings, connection=connection, collection_name="bank_docs", async_mode=True)


async def ingest() -> int:
    """Load the PDFs, split them into chunks and store their embeddings.

    Returns:
        int: Number of chunks stored.
    """
    pages = []
    for pdf in sorted(DOCS_DIR.glob("*.pdf")):
        pages.extend(PyPDFLoader(str(pdf)).load())
    chunks = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=100).split_documents(pages)

    store = _store()
    await store.adelete_collection()  # start fresh
    await store.acreate_collection()
    await store.aadd_documents(chunks)
    return len(chunks)


async def search(query: str, k: int = 3) -> list[Document]:
    """Return the k chunks most similar to the query.

    Args:
        query: The question to search for.
        k: How many chunks to return.

    Returns:
        list[Document]: Matching chunks; metadata holds the source file and page.
    """
    return await _store().asimilarity_search_with_score(query, k=k)
