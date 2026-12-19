"""Server start. /chat talks to HP_URL; the web page uses its own simulator on localhost only."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
if (HERE / ".env").exists():
    for line in (HERE / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#") and line.split("=", 1)[1].strip():
            os.environ.setdefault(*[x.strip() for x in line.split("=", 1)])

if __name__ == "__main__":
    import uvicorn
    os.environ.setdefault("AYLA_WARM", "1")
    if not os.getenv("HP_URL"):
        print("DİQQƏT: HP_URL yoxdur, /chat lokal simulyatora qoşulacaq. Təhvildən əvvəl təşkilatçının ünvanını yazın.", flush=True)
    sim = os.getenv("AYLA_SIM_PORT", "8765")
    os.environ.setdefault("AYLA_PRACTICE_URL", "http://127.0.0.1:" + sim)
    job = subprocess.Popen([sys.executable, "service.py", "--port", sim, "--db", str(Path(tempfile.mkdtemp()) / "sim.sqlite3")])
    try:
        uvicorn.run("main:app", host=os.getenv("HOST", "0.0.0.0" if os.getenv("PORT") else "127.0.0.1"),
                    port=int(os.getenv("PORT", "8080")), access_log=False)
    finally:
        job.terminate()
