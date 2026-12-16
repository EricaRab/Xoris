"""Stockage vectoriel avec ChromaDB.

Rôle : conserver les embeddings des chunks pour ne pas les recalculer à chaque
requête. Le calcul du cosinus reste de notre côté (conformément aux étapes du TER).

Deux collections :
  - "cv_chunks" : chunks des CV candidats
  - "jd_chunks" : chunks des offres d'emploi

Chaque chunk est stocké avec :
  - embedding  (vecteur float32, 384 dims — all-MiniLM-L6-v2)
  - metadata   (nom du fichier source, hash du contenu, index du chunk, positions, timestamp)
  - document   (texte brut du chunk)

Optimisations :
  - cache mémoire LRU en plus de ChromaDB (évite les lectures disque répétées) ;
  - encodage par lots : tous les chunks manquants d'une requête (plusieurs CV + JD)
    sont encodés en un seul appel au modèle ;
  - hash SHA-256 du texte complet (et non des 5 000 premiers caractères), avec le
    nom du modèle pour éviter de mélanger des vecteurs de modèles différents.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

import config  # noqa: F401  (charge .env)
from core import embeddings as core_embeddings
from core.chunking import Chunk, chunk_text
from core.preprocessing import clean_text

CHROMA_DIR = os.getenv("CHROMA_DIR", os.path.join(os.path.dirname(__file__), "chroma_db"))
MAX_MEMORY_DOCS = 64

_client = None
_client_lock = threading.RLock()
_store_lock = threading.RLock()
_memory_cache: "OrderedDict[Tuple[str, str], EmbeddedDocument]" = OrderedDict()


@dataclass
class EmbeddedDocument:
    """Chunks d'un document et matrice d'embeddings associée (lignes normalisées L2)."""

    chunks: List[Chunk]
    embeddings: np.ndarray

    @property
    def texts(self) -> List[str]:
        return [c.text for c in self.chunks]

    def __len__(self) -> int:
        return len(self.chunks)


def _empty_document() -> EmbeddedDocument:
    return EmbeddedDocument(chunks=[], embeddings=np.zeros((0, 0), dtype=np.float32))


def get_chroma_client():
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                import chromadb
                from chromadb.config import Settings

                path = os.getenv("CHROMA_DIR", CHROMA_DIR)
                os.makedirs(path, exist_ok=True)
                _client = chromadb.PersistentClient(
                    path=path,
                    settings=Settings(anonymized_telemetry=False),
                )
                print(f"[vector_store] ChromaDB prêt dans {path}")
    return _client


def _get_collection(name: str):
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=name,
        metadata={"hnsw:space": "cosine"},
    )


def _doc_id(content_hash: str, chunk_index: int) -> str:
    return f"{content_hash[:16]}_chunk{chunk_index}"


def _source_hash(text: str) -> str:
    """Hash stable d'un texte nettoyé, incluant le modèle d'embeddings courant."""
    cleaned = clean_text(text)
    payload = f"{core_embeddings.model_name()}::{cleaned}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:32]


def _cache_get(key: Tuple[str, str]) -> Optional[EmbeddedDocument]:
    doc = _memory_cache.get(key)
    if doc is not None:
        _memory_cache.move_to_end(key)
    return doc


def _cache_put(key: Tuple[str, str], doc: EmbeddedDocument) -> None:
    _memory_cache[key] = doc
    _memory_cache.move_to_end(key)
    while len(_memory_cache) > MAX_MEMORY_DOCS:
        _memory_cache.popitem(last=False)


def _clear_memory_cache() -> None:
    """Vide le cache mémoire (les embeddings restent dans ChromaDB)."""
    _memory_cache.clear()


def _load_from_chroma(collection_name: str, content_hash: str) -> Optional[EmbeddedDocument]:
    try:
        collection = _get_collection(collection_name)
        existing = collection.get(
            where={"content_hash": content_hash},
            include=["embeddings", "documents", "metadatas"],
        )
    except Exception as exc:  # pragma: no cover - dépend de ChromaDB
        print(f"[vector_store] Lecture ChromaDB impossible pour '{collection_name}' : {exc}")
        return None

    ids = existing.get("ids") or []
    if not ids:
        return None
    documents = existing.get("documents") or []
    metadatas = existing.get("metadatas") or []
    raw_embeddings = existing.get("embeddings")
    if raw_embeddings is None or len(raw_embeddings) == 0:
        return None

    order = sorted(
        range(len(metadatas)),
        key=lambda i: int(metadatas[i].get("chunk_index", i)),
    )
    chunks: List[Chunk] = []
    for i in order:
        meta = metadatas[i]
        chunks.append(
            Chunk(
                text=documents[i],
                index=int(meta.get("chunk_index", i)),
                char_start=int(meta.get("char_start", 0)),
                char_end=int(meta.get("char_end", 0)),
            )
        )
    matrix = np.asarray(raw_embeddings, dtype=np.float32)
    if matrix.ndim == 1:
        matrix = matrix.reshape(1, -1)
    matrix = matrix[order]
    return EmbeddedDocument(chunks=chunks, embeddings=matrix)


def _store_in_chroma(
    collection_name: str,
    content_hash: str,
    source_name: str,
    chunks: List[Chunk],
    embeddings: np.ndarray,
) -> None:
    collection = _get_collection(collection_name)
    ids = [_doc_id(content_hash, c.index) for c in chunks]
    documents = [c.text for c in chunks]
    metadatas = [
        {
            "source": source_name or "document",
            "content_hash": content_hash,
            "chunk_index": c.index,
            "char_start": c.char_start,
            "char_end": c.char_end,
            "word_count": c.word_count,
            "stored_at": int(time.time()),
        }
        for c in chunks
    ]
    collection.add(
        ids=ids,
        embeddings=np.asarray(embeddings, dtype=np.float32).tolist(),
        documents=documents,
        metadatas=metadatas,
    )
    print(f"[vector_store] {len(chunks)} chunks stockés pour '{source_name}'")


def get_document_embeddings(
    text: str,
    source_name: str = "document",
    collection_name: str = "cv_chunks",
) -> EmbeddedDocument:
    """Retourne les chunks et embeddings d'un document (cache mémoire → ChromaDB → calcul)."""
    return get_documents_embeddings([(text, source_name, collection_name)])[0]


def get_documents_embeddings(
    items: Sequence[Tuple[str, str, str]],
) -> List[EmbeddedDocument]:
    """Version par lots : encode en un seul appel tous les chunks manquants.

    ``items`` contient des tuples ``(texte, nom_source, collection)``.
    Retourne une liste d'``EmbeddedDocument`` dans le même ordre.
    """
    if not items:
        return []

    results: List[Optional[EmbeddedDocument]] = [None] * len(items)

    with _store_lock:
        # 1. Nettoyage et déduplication des demandes identiques dans ce lot
        groups: "Dict[Tuple[str, str], List[Tuple[int, str, str, str, str]]]" = {}
        for idx, (text, source_name, collection_name) in enumerate(items):
            cleaned = clean_text(text or "")
            if not cleaned:
                results[idx] = _empty_document()
                continue
            collection = collection_name or "cv_chunks"
            content_hash = _source_hash(cleaned)
            key = (collection, content_hash)
            groups.setdefault(key, []).append(
                (idx, cleaned, source_name or "document", collection, content_hash)
            )

        misses: List[Tuple[Tuple[str, str], List[Tuple[int, str, str, str, str]], List[Chunk]]] = []

        # 2. Cache mémoire puis ChromaDB, sinon préparation des chunks
        for key, entries in groups.items():
            cached = _cache_get(key)
            if cached is not None:
                for entry in entries:
                    results[entry[0]] = cached
                continue

            collection, content_hash = key
            doc = _load_from_chroma(collection, content_hash)
            if doc is not None:
                _cache_put(key, doc)
                for entry in entries:
                    results[entry[0]] = doc
                continue

            first = entries[0]
            chunks = chunk_text(first[1])
            if not chunks:
                doc = _empty_document()
                _cache_put(key, doc)
                for entry in entries:
                    results[entry[0]] = doc
                continue
            misses.append((key, entries, chunks))

        # 3. Un seul appel au modèle pour tous les chunks manquants
        if misses:
            flat_texts: List[str] = []
            slices = []
            for key, entries, chunks in misses:
                start = len(flat_texts)
                flat_texts.extend(c.text for c in chunks)
                slices.append((key, entries, chunks, start, len(flat_texts)))

            matrix = core_embeddings.encode(flat_texts)
            matrix = np.asarray(matrix, dtype=np.float32)
            if matrix.ndim == 1:
                matrix = matrix.reshape(1, -1)

            for key, entries, chunks, start, end in slices:
                doc_embeddings = matrix[start:end]
                doc = EmbeddedDocument(chunks=chunks, embeddings=doc_embeddings)
                _store_in_chroma(
                    collection_name=key[0],
                    content_hash=key[1],
                    source_name=entries[0][2],
                    chunks=chunks,
                    embeddings=doc_embeddings,
                )
                _cache_put(key, doc)
                for entry in entries:
                    results[entry[0]] = doc

    return [doc if doc is not None else _empty_document() for doc in results]


def store_document(
    text: str,
    source_name: str,
    collection_name: str = "cv_chunks",
) -> List[Chunk]:
    """Découpe, encode (si nécessaire) et stocke un document. Retourne ses chunks."""
    doc = get_document_embeddings(text, source_name, collection_name)
    return doc.chunks


def get_embeddings(
    text: str,
    source_name: str,
    collection_name: str = "cv_chunks",
) -> Tuple[List[Chunk], np.ndarray]:
    """Compatibilité : retourne ``(chunks, matrice_embeddings)`` pour un document."""
    doc = get_document_embeddings(text, source_name, collection_name)
    return doc.chunks, doc.embeddings


def _fetch_chunks(content_hash: str, collection_name: str) -> List[Chunk]:
    """Reconstruit les objets Chunk depuis un document stocké."""
    doc = _load_from_chroma(collection_name, content_hash)
    return doc.chunks if doc is not None else []


def delete_document(text: str, collection_name: str = "cv_chunks") -> int:
    """Supprime tous les chunks d'un document de ChromaDB. Retourne le nombre supprimé."""
    content_hash = _source_hash(text)
    collection = _get_collection(collection_name)
    existing = collection.get(where={"content_hash": content_hash}, include=["metadatas"])
    if existing["ids"]:
        collection.delete(ids=existing["ids"])
        with _store_lock:
            _memory_cache.pop((collection_name, content_hash), None)
        return len(existing["ids"])
    return 0


def collection_stats() -> dict:
    """Retourne le nombre de chunks dans chaque collection (utilisé par /api/health)."""
    client = get_chroma_client()
    stats = {}
    for name in ["cv_chunks", "jd_chunks"]:
        try:
            col = client.get_or_create_collection(name)
            stats[name] = col.count()
        except Exception:
            stats[name] = 0
    return stats
