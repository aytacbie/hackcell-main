"""Submission files without keys, databases and history.

python package.py T07 "Komanda adı" https://ünvan/chat   -> T07.zip and T07.txt
"""
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
code = sys.argv[1] if len(sys.argv) > 1 else ""
if not re.fullmatch(r"T\d\d", code):
    sys.exit('Nümunə: python package.py T07 "Komanda adı" https://ünvan/chat')
name, url = (sys.argv[2:4] + ["", ""])[:2]
if url and not re.fullmatch(r"https://[^\s/?#@]+(/[^\s?#]*)?/chat", url):
    sys.exit("Ünvan https:// ilə başlamalı, /chat ilə bitməli və parametrsiz olmalıdır.")
SKIP = {".venv", "models", "__pycache__", ".git", ".env", ".eval_cache.json", "NUMAYIS.md", "RAG_SINAQ.bat", "RAG_MUQAYISE.bat", f"{code}.txt"}
target = HERE / f"{code}.zip"
files = [f for f in sorted(HERE.rglob("*")) if f.is_file() and not SKIP & set(f.relative_to(HERE).parts)
         and ".sqlite3" not in f.name and f.suffix not in (".zip", ".log")]
for f in files:
    if re.search(rb"sk-ant-[A-Za-z0-9_-]{8,}", f.read_bytes()):
        sys.exit(f"Açar tapıldı, arxiv yaradılmadı: {f.name}")
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
    for f in files:
        z.write(f, f"Hackcell/{f.relative_to(HERE).as_posix()}")
print(target.name, len(files), "fayl")
if url:
    (HERE / f"{code}.txt").write_text(f"team={code}\nname={name}\nurl={url}\nbuild={target.name}\n", encoding="utf-8")
    print((HERE / f"{code}.txt").read_text(encoding="utf-8"))
