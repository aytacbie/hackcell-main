"""Download the embedding model once (about 135 MB, MIT licence, intfloat/multilingual-e5-small). python get_embedder.py"""
import hashlib
import sys
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx/"
FILES = {  # our name: (their name, sha256)
    "model_int8.onnx": ("model_qint8_avx512_vnni.onnx", "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"),
    "tokenizer.json": ("tokenizer.json", "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39")}
FOLDER = Path(__file__).resolve().parent / "models" / "multilingual-e5-small"


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


if __name__ == "__main__":
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name, (remote, expected) in FILES.items():
        target, part = FOLDER / name, FOLDER / (name + ".part")
        if target.exists() and digest(target) == expected:
            continue
        print("Yüklənir:", name, flush=True)
        try:
            with urllib.request.urlopen(BASE + remote, timeout=60) as r, open(part, "wb") as f:
                while block := r.read(1 << 20):
                    f.write(block)
        except OSError as error:
            sys.exit(f"Yüklənmədi ({type(error).__name__}). Embedding olmadan bot söz axtarışı ilə işləyir.")
        if digest(part) != expected:
            part.unlink()
            sys.exit(f"{name}: fayl gözlənilənlə uyğun gəlmir, silindi.")
        part.replace(target)
    print("Embedding modeli hazırdır.")
