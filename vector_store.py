"""
Vector store using ChromaDB.

Role: persist chunk embeddings so we don't recompute them on every request.
      We still compute cosine similarity OURSELVES (conformément aux étapes TER).

Two ChromaDB collections:
  - "cv_chunks"  : chunks from candidate CVs
  - "jd_chunks"  : chunks from job descriptions

Each chunk is stored with:
  - embedding  (float32 vector, 384 dims from all-MiniLM-L6-v2)
  - metadata   (source filename, chunk index, char positions, upload timestamp)
  - document   (raw chunk text)
"""
from __future__ import annotations

import hashlib
import os
import time
from typing import List, Optional

import numpy as np

# ChromaDB — local persistent SQLite-backed vector store
import chromadb
from chromadb.config import Settings

from core.chunking import Chunk, chunk_text
from core.embeddings import encode
from core.preprocessing import clean_text

# ---------------------------------------------------------------------------
# ChromaDB setup — persistent local storage
# ---------------------------------------------------------------------------
CHROMA_DIR = os.getenv("CHROMA_DIR", os.path.join(os.path.dirname(__file__), "chroma_db"))

_client: Optional[chromadb.PersistentClient] = None


def get_chroma_client() -> chromadb.PersistentClient:
    global _client
    if _client is None:
        os.makedirs(CHROMA_DIR, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=CHROMA_DIR,
            settings=Settings(anonymized_telemetry=False),
        )
        print(f"[vector_store] ChromaDB ready at {CHROMA_DIR}")
    return _client


def _get_collection(name: str):
    """Get or create a ChromaDB collection."""
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},  # tells Chroma the space, but we compute ourselves
    )


# ---------------------------------------------------------------------------
# Document fingerprint — used as namespace to avoid duplicate storage
# ---------------------------------------------------------------------------
def _doc_id(source: str, chunk_index: int) -> str:
    """Generate a stable unique ID for a chunk."""
    h = hashlib.md5(source.encode()).hexdigest()[:8]
    return f"{h}_chunk{chunk_index}"


def _source_hash(text: str) -> str:
    """Short hash of document text to detect if already stored."""
    return hashlib.sha256(text[:5000].encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# Store chunks + embeddings
# ---------------------------------------------------------------------------
def store_document(
    text: str,
    source_name: str,
    collection_name: str = "cv_chunks",
) -> List[Chunk]:
    """
    Chunk a document, compute embeddings, and store everything in ChromaDB.

    If the same document (same content hash) is already stored, skip recomputation
    and return the existing chunks — this is the main performance benefit.

    Returns the list of Chunk objects (needed for our own cosine computation).
    """
    collection = _get_collection(collection_name)
    content_hash = _source_hash(text)

    # Check if already stored (query by metadata filter)
    existing = collection.get(
        where={"content_hash": content_hash},
        limit=1,
        include=["metadatas"],
    )
    if existing["ids"]:
        print(f"[vector_store] '{source_name}' already in ChromaDB — reusing stored embeddings")
        return _fetch_chunks(content_hash, collection_name)

    # Not stored yet → chunk + encode + store
    cleaned = clean_text(text)
    chunks = chunk_text(cleaned)
    if not chunks:
        return []

    chunk_texts = [c.text for c in chunks]
    embeddings = encode(chunk_texts)  # shape (n, 384) — we compute this ourselves
    # Normalize to list[list[float]] for ChromaDB
    emb_list = embeddings.tolist() if hasattr(embeddings, "tolist") else [e.tolist() for e in embeddings]

    ids       = [_doc_id(content_hash, c.index) for c in chunks]
    documents = chunk_texts
    metadatas = [
        {
            "source": source_name,
            "content_hash": content_hash,
            "chunk_index": c.index,
            "char_start": c.char_start,
            "char_end": c.char_end,
            "word_count": c.word_count,
            "stored_at": int(time.time()),
        }
        for c in chunks
    ]

    collection.add(ids=ids, embeddings=emb_list, documents=documents, metadatas=metadatas)
    print(f"[vector_store] Stored {len(chunks)} chunks for '{source_name}'")
    return chunks


# ---------------------------------------------------------------------------
# Retrieve stored embeddings for a document
# ---------------------------------------------------------------------------
def get_embeddings(
    text: str,
    source_name: str,
    collection_name: str = "cv_chunks",
) -> tuple[List[Chunk], np.ndarray]:
    """
    Return (chunks, embeddings_matrix) for a document.

    Tries ChromaDB first; falls back to live computation if not cached.
    The caller uses these embeddings to compute cosine similarity themselves.
    """
    content_hash = _source_hash(text)
    collection = _get_collection(collection_name)

    existing = collection.get(
        where={"content_hash": content_hash},
        include=["embeddings", "documents", "metadatas"],
    )

    if existing["ids"]:
        # Reconstruct Chunk objects from stored metadata
        chunks = []
        for doc, meta in zip(existing["documents"], existing["metadatas"]):
            chunks.append(Chunk(
                text=doc,
                index=meta["chunk_index"],
                char_start=meta["char_start"],
                char_end=meta["char_end"],
            ))
        # Sort by chunk index to preserve order
        chunks.sort(key=lambda c: c.index)
        emb_matrix = np.array(existing["embeddings"], dtype=np.float32)
        # Re-sort embeddings to match chunk order
        order = sorted(range(len(existing["metadatas"])), key=lambda i: existing["metadatas"][i]["chunk_index"])
        emb_matrix = emb_matrix[order]
        print(f"[vector_store] Cache hit for '{source_name}' — {len(chunks)} chunks loaded from ChromaDB")
        return chunks, emb_matrix

    # Cache miss — compute and store
    chunks = store_document(text, source_name, collection_name)
    if not chunks:
        return [], np.array([])
    chunk_texts = [c.text for c in chunks]
    emb_matrix = encode(chunk_texts)
    return chunks, np.atleast_2d(emb_matrix)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _fetch_chunks(content_hash: str, collection_name: str) -> List[Chunk]:
    """Reconstruct Chunk objects from a stored document."""
    collection = _get_collection(collection_name)
    result = collection.get(
        where={"content_hash": content_hash},
        include=["documents", "metadatas"],
    )
    chunks = []
    for doc, meta in zip(result["documents"], result["metadatas"]):
        chunks.append(Chunk(
            text=doc,
            index=meta["chunk_index"],
            char_start=meta["char_start"],
            char_end=meta["char_end"],
        ))
    chunks.sort(key=lambda c: c.index)
    return chunks


def delete_document(text: str, collection_name: str = "cv_chunks") -> int:
    """Remove all chunks for a document from ChromaDB. Returns number deleted."""
    content_hash = _source_hash(text)
    collection = _get_collection(collection_name)
    existing = collection.get(where={"content_hash": content_hash}, include=["metadatas"])
    if existing["ids"]:
        collection.delete(ids=existing["ids"])
        return len(existing["ids"])
    return 0


def collection_stats() -> dict:
    """Return basic stats about stored collections (useful for /api/health)."""
    client = get_chroma_client()
    stats = {}
    for name in ["cv_chunks", "jd_chunks"]:
        try:
            col = client.get_or_create_collection(name)
            stats[name] = col.count()
        except Exception:
            stats[name] = 0
    return stats
