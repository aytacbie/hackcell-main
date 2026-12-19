"""Third ranking for the search: meaning. An embedding model on the CPU and a vector database in one file (sqlite-vec).

pip install -r requirements-embed.txt; python get_embedder.py. Without them the search uses words only.
"""
import functools
import hashlib
import os
import sqlite3
import threading
from pathlib import Path
import numpy as np

FILES = Path(os.getenv("AYLA_EMBEDDER", Path(__file__).parent / "models" / "multilingual-e5-small"))
DATABASE = os.getenv("AYLA_VECTORS", str(FILES / "vectors.sqlite3"))
MODEL = "multilingual-e5-small int8"  # another model: every vector is computed again
NEAREST = 40  # rows the database returns for one query


class Embedder:
    """multilingual-e5-small. Messages are never sent anywhere for this step."""
    def __init__(self, folder=FILES):
        import onnxruntime
        from tokenizers import Tokenizer
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(512)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        options.enable_cpu_mem_arena = False  # memory goes back to the system after each call
        self.session = onnxruntime.InferenceSession(str(folder / "model_int8.onnx"), options, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.query = functools.lru_cache(512)(lambda text: self.vectors(["query: " + text])[0].tobytes())

    def vectors(self, texts):
        batch = self.tokenizer.encode_batch(texts)
        ids = np.array([x.ids for x in batch], dtype=np.int64)
        mask = np.array([x.attention_mask for x in batch], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        hidden = self.session.run(None, {k: v for k, v in feed.items() if k in self.inputs})[0]
        mean = (hidden * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
        return (mean / np.linalg.norm(mean, axis=1, keepdims=True)).astype(np.float32)


class VectorDB:
    """One row for a section. Only new and changed sections are embedded again, removed ones are deleted."""
    def __init__(self, passages, embedder, path=DATABASE):
        self.embedder, self.lock = embedder, threading.Lock()
        try:
            self.db = self.open(path)
            self.changed = self.sync(passages)
        except sqlite3.DatabaseError:  # read-only disk or a damaged file: keep the index in memory
            self.db = self.open(":memory:")
            self.changed = self.sync(passages)

    @staticmethod
    def open(path):
        import sqlite_vec
        db = sqlite3.connect(path, timeout=60, check_same_thread=False, isolation_level=None)
        db.enable_load_extension(True)
        sqlite_vec.load(db)
        db.enable_load_extension(False)
        return db

    def sync(self, passages):
        wanted = {k: hashlib.sha256(f"{MODEL}\n{text}".encode()).hexdigest() for k, text in passages.items()}
        self.db.execute("begin immediate")  # two processes that start together do not write at once
        try:
            self.db.execute("create table if not exists digests(id text primary key, digest text not null)")
            self.db.execute("create virtual table if not exists sections using vec0("
                            "id text primary key, embedding float[384] distance_metric=cosine)")
            have = dict(self.db.execute("select id, digest from digests"))
            stale = [(k,) for k in have if have[k] != wanted.get(k)]
            self.db.executemany("delete from sections where id = ?", stale)
            self.db.executemany("delete from digests where id = ?", stale)
            fresh = sorted((k for k in wanted if have.get(k) != wanted[k]), key=lambda k: len(passages[k]))
            for i in range(0, len(fresh), 8):
                part = fresh[i:i + 8]
                rows = self.embedder.vectors(["passage: " + passages[k] for k in part])
                self.db.executemany("insert into sections(id, embedding) values (?, ?)", [(k, v.tobytes()) for k, v in zip(part, rows)])
                self.db.executemany("insert into digests values (?, ?)", [(k, wanted[k]) for k in part])
            self.db.execute("commit")
        except BaseException:
            if self.db.in_transaction:
                self.db.execute("rollback")
            raise
        return len(fresh), len(stale)

    def scores(self, text, k=NEAREST):
        """{section: similarity} of the nearest sections."""
        query = self.embedder.query(text)
        with self.lock:
            rows = self.db.execute("select id, distance from sections where embedding match ? and k = ?", (query, k)).fetchall()
        return {i: 1 - distance for i, distance in rows}
