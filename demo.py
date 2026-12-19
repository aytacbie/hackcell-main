"""Local start: simulator + Hackcell + web page. --test runs every automated check."""
import os
import socket
import subprocess
import sys
import tempfile
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from hp_client import request

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
ENV = Path(os.getenv("AYLA_ENV_FILE") or HERE / ".env")  # the key may stay in another folder
if ENV.exists():
    for line in ENV.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip())


def local_port(preferred):
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", preferred))
        except OSError:
            sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


testing = "--test" in sys.argv
sim = local_port(0 if testing else 8765)
port = local_port(0 if testing else 8080)
url = f"http://127.0.0.1:{port}"
os.environ.update(HP_URL=f"http://127.0.0.1:{sim}", AYLA_PRACTICE_URL=f"http://127.0.0.1:{sim}", PYTHONUTF8="1")
if testing:
    os.environ["AYLA_OFFLINE"] = "1"  # free and repeatable; the live model has its own check, eval_live.py
with tempfile.TemporaryDirectory() as tmp:
    os.environ["AYLA_DB"] = str(Path(tmp) / "ayla.sqlite3")
    jobs = []
    try:
        for args in (["service.py", "--port", str(sim), "--db", str(Path(tmp) / "sim.sqlite3")],
                     ["-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log", "--log-level", "warning"]):
            jobs.append(subprocess.Popen([sys.executable, *args], stdout=subprocess.DEVNULL if testing else None))
        for _ in range(150):
            if any(j.poll() is not None for j in jobs):
                sys.exit("Server açılmadı. Asılılıqları və portları yoxlayın.")
            if request(url + "/health", timeout=1)[0] == 200 and request(os.environ["HP_URL"] + "/account", timeout=1)[0] == 401:
                break
            time.sleep(.1)
        else:
            sys.exit("Server cavab vermədi.")
        if testing:
            os.environ["AYLA_CHAT"] = url + "/chat"
            checks = [["check_public.py", "--url", url + "/chat"], ["-m", "unittest", "test_backend"],
                      ["-m", "unittest", "test_dialogue"], ["-m", "unittest", "test_brain"], ["-m", "unittest", "test_link"], ["-m", "unittest", "test_budget"], ["-m", "unittest", "test_pairs"], ["-m", "unittest", "test_retrieval"]]
            with ThreadPoolExecutor(8) as pool:
                done = list(pool.map(lambda a: subprocess.run([sys.executable, *a], capture_output=True, text=True, encoding="utf-8"), checks))
            for args, result in zip(checks, done):
                print("==", " ".join(args[-1:]), "OK" if result.returncode == 0 else "XƏTA")
                print((result.stdout + result.stderr).strip()[-1800:], "\n")
            sys.exit(any(r.returncode for r in done))
        state = request(url + "/health")[1]
        print(f"\nHackcell: {url}\nMühərrik: {state['engine']} ({state['model']})", flush=True)
        if state["engine"] != "llm":
            print("API girişi yoxdur, ehtiyat rejim işləyir. README.md, 'Modeli qoşmaq' bölməsinə baxın.", flush=True)
        print("Dayandırmaq üçün Ctrl+C", flush=True)
        if "--no-browser" not in sys.argv:
            webbrowser.open(url)
        jobs[1].wait()
    except KeyboardInterrupt:
        pass
    finally:
        for job in jobs:
            if job.poll() is None:
                job.terminate()
            job.wait()
