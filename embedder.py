"""Optional third ranking for the search: meaning. pip install -r requirements-embed.txt; python get_embedder.py; AYLA_EMBED=1.

Takes about 600 MB of memory, so it is off on a small server.
"""
import hashlib
import json
import os
from pathlib import Path
import numpy as np

FILES = Path(os.getenv("AYLA_EMBEDDER", Path(__file__).parent / "models" / "multilingual-e5-small"))


class Embedder:
    """multilingual-e5-small on the CPU. Messages are never sent anywhere for this step."""
    def __init__(self, passages):
        folder = FILES
        self.ids, self.texts = list(passages), ["passage: " + t for t in passages.values()]
        import onnxruntime
        from tokenizers import Tokenizer
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(512)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = onnxruntime.InferenceSession(str(folder / "model_int8.onnx"), options, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.base = self.stored(folder)

    def vectors(self, texts):
        parts = []
        for i in range(0, len(texts), 16):
            batch = self.tokenizer.encode_batch(texts[i:i + 16])
            ids = np.array([x.ids for x in batch], dtype=np.int64)
            mask = np.array([x.attention_mask for x in batch], dtype=np.int64)
            feed = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
            hidden = self.session.run(None, {k: v for k, v in feed.items() if k in self.inputs})[0]
            mean = (hidden * mask[..., None]).sum(1) / mask.sum(1, keepdims=True)
            parts.append(mean / np.linalg.norm(mean, axis=1, keepdims=True))
        return np.concatenate(parts)

    def stored(self, folder):
        """Vectors of the base are computed once and again only after the base has changed."""
        texts = self.texts
        path = folder / f"index-{hashlib.sha256(json.dumps(texts).encode()).hexdigest()[:16]}.npy"
        try:
            found = np.load(path)
            if len(found) == len(texts):
                return found
        except (OSError, ValueError):
            pass
        found = self.vectors(texts)
        try:
            np.save(path, found)
        except OSError:  # a read-only server computes them at every start
            pass
        return found

    def scores(self, text):
        return dict(zip(self.ids, (self.base @ self.vectors(["query: " + text])[0]).tolist()))
