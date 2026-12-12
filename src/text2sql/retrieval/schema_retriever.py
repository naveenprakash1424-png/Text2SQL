"""Schema retrieval (the RAG layer).

Given a question, decide which tables the LLM should see.

Two modes, chosen automatically:
  * full_schema  -- small databases: send every table. No embedding model and
                    no vector store are loaded at all.
  * vector_search -- larger databases: embed the question and fetch the most
                    similar tables from ChromaDB, then add directly related
                    tables (through foreign keys) so joins stay possible.

Nothing heavy is imported or loaded until it is actually needed.
"""
import hashlib
import json
from pathlib import Path

from ..exceptions import MissingDependencyError, RetrievalError
from ..formatter import format_table_schema


class SentenceTransformerEmbedder:
    """Default embedder. Loads the model on first use, not at import time."""

    def __init__(self, model_name="all-MiniLM-L6-v2"):
        self.name = model_name
        self._model = None

    def embed(self, texts):
        if self._model is None:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as exc:
                raise MissingDependencyError(
                    "Vector retrieval needs the 'sentence-transformers' package. "
                    "Install it with: pip install sentence-transformers",
                    {"package": "sentence-transformers"},
                ) from exc
            self._model = SentenceTransformer(self.name)
        return self._model.encode(list(texts), show_progress_bar=False).tolist()


class SchemaRetriever:
    def __init__(
        self,
        *,
        collection_name="db_schema",
        persist_dir=None,
        embedder=None,
        top_k=3,
        full_schema_threshold=8,
        include_related=True,
        max_tables=6,
    ):
        """
        collection_name       -- ChromaDB collection; use a different name per database
        persist_dir           -- where ChromaDB stores data (default: ~/.cache/text2sql)
        embedder              -- any object with .name and .embed(list_of_texts)
        top_k                 -- how many similar tables to fetch in vector mode
        full_schema_threshold -- at or below this many tables, skip retrieval entirely
        include_related       -- also add tables linked by foreign keys
        max_tables            -- upper limit on tables returned in vector mode
        """
        self.collection_name = collection_name
        self.persist_dir = Path(persist_dir) if persist_dir else Path.home() / ".cache" / "text2sql"
        self.embedder = embedder or SentenceTransformerEmbedder()
        self.top_k = top_k
        self.full_schema_threshold = full_schema_threshold
        self.include_related = include_related
        self.max_tables = max_tables

        self._tables = None       # structured table dicts from the adapter
        self._by_name = {}
        self._texts = {}          # table_name -> prompt text
        self._client = None
        self._collection = None   # None means "full schema mode"

    # ---------------- indexing ----------------
    def ensure_index(self, tables):
        """Prepare retrieval for these tables (the list from adapter.get_all_table_schemas()).

        Cheap to call on every start-up: the vector index is rebuilt only when
        the schema (or the embedding model) has changed since last time.
        """
        self._tables = list(tables)
        self._by_name = {t["table_name"]: t for t in self._tables}
        self._texts = {t["table_name"]: format_table_schema(t) for t in self._tables}
        self._collection = None

        if len(self._tables) <= self.full_schema_threshold:
            return {"mode": "full_schema", "tables": len(self._tables), "rebuilt": False}

        fingerprint = self._fingerprint()
        existing = self._get_existing_collection()
        if existing is not None and (existing.metadata or {}).get("schema_fingerprint") == fingerprint:
            self._collection = existing
            return {"mode": "vector_search", "tables": len(self._tables), "rebuilt": False}

        self._collection = self._rebuild_collection(fingerprint)
        return {"mode": "vector_search", "tables": len(self._tables), "rebuilt": True}

    def _fingerprint(self):
        payload = json.dumps(self._tables, sort_keys=True) + "|" + str(self.embedder.name)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _get_client(self):
        if self._client is None:
            try:
                import chromadb
            except ImportError as exc:
                raise MissingDependencyError(
                    "Vector retrieval needs the 'chromadb' package. "
                    "Install it with: pip install chromadb",
                    {"package": "chromadb"},
                ) from exc
            try:
                self.persist_dir.mkdir(parents=True, exist_ok=True)
                self._client = chromadb.PersistentClient(path=str(self.persist_dir))
            except Exception as exc:
                raise RetrievalError(f"Could not open the vector store: {exc}") from exc
        return self._client

    def _get_existing_collection(self):
        try:
            return self._get_client().get_collection(self.collection_name)
        except MissingDependencyError:
            raise
        except RetrievalError:
            raise
        except Exception:
            return None  # collection does not exist yet

    def _rebuild_collection(self, fingerprint):
        client = self._get_client()
        try:
            try:
                client.delete_collection(self.collection_name)
            except Exception:
                pass  # nothing to delete on first run
            collection = client.create_collection(
                name=self.collection_name,
                metadata={"schema_fingerprint": fingerprint},
            )
            names = list(self._texts)
            documents = [self._texts[name] for name in names]
            collection.add(
                ids=names,
                documents=documents,
                embeddings=self.embedder.embed(documents),
                metadatas=[{"table_name": name} for name in names],
            )
            return collection
        except MissingDependencyError:
            raise
        except Exception as exc:
            raise RetrievalError(f"Could not build the schema index: {exc}") from exc

    # ---------------- retrieval ----------------
    def retrieve(self, question):
        """Return the tables to show the LLM, as a list of JSON-serializable dicts:
        {"table_name", "schema_text", "distance", "reason"}.
        reason is "all", "similar" or "related". distance is None unless "similar".
        """
        if self._tables is None:
            raise RetrievalError("Call ensure_index(tables) before retrieve().")
        if not question or not question.strip():
            raise RetrievalError("The question is empty.")

        if self._collection is None:  # full schema mode
            return [self._entry(t["table_name"], None, "all") for t in self._tables]

        count = min(self.top_k, len(self._tables))
        try:
            result = self._collection.query(
                query_embeddings=self.embedder.embed([question]),
                n_results=count,
                include=["distances"],
            )
        except MissingDependencyError:
            raise
        except Exception as exc:
            raise RetrievalError(f"Schema search failed: {exc}") from exc

        names = result["ids"][0]
        distances = result["distances"][0]
        entries = [self._entry(n, float(d), "similar") for n, d in zip(names, distances)]

        if self.include_related:
            room = max(self.max_tables - len(entries), 0)
            for name in self._related_names(names)[:room]:
                entries.append(self._entry(name, None, "related"))
        return entries

    def _related_names(self, selected):
        """Tables linked to the selected ones by foreign keys: parents first, then children."""
        chosen = set(selected)
        related = []

        def add(name):
            if name in self._by_name and name not in chosen and name not in related:
                related.append(name)

        for name in selected:  # parents: tables this table points to
            for fk in self._by_name[name]["foreign_keys"]:
                add(fk["references_table"])
        for name in selected:  # children: tables that point to this table
            for other in self._tables:
                if any(fk["references_table"] == name for fk in other["foreign_keys"]):
                    add(other["table_name"])
        return related

    def _entry(self, name, distance, reason):
        return {
            "table_name": name,
            "schema_text": self._texts[name],
            "distance": distance,
            "reason": reason,
        }
