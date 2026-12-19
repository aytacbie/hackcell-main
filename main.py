"""Hackcell HTTP layer. One uvicorn worker. Session locks isolate concurrent conversations."""
import hashlib
import json
import os
import sqlite3
import time
from contextlib import asynccontextmanager, closing
from pathlib import Path
from threading import Lock, Thread
from fastapi import FastAPI, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
import brain
import budget
import link
import model
import retrieval
from hp_client import BASE, request
from knowledge import KB, answer
from payment import PACKS

PRACTICE = os.getenv("AYLA_PRACTICE_URL", "").rstrip("/")  # simulator for our own interface only
FIXTURES = ("split", "standard", "exact", "wallet", "low", "blocked", "used94", "used95", "weekly", "offline",
            "reject_once", "lost_once")
HERE = Path(__file__).resolve().parent
db_path = os.getenv("AYLA_DB", str(HERE / "ayla.sqlite3"))
locks = [Lock() for _ in range(257)]
with closing(sqlite3.connect(db_path)) as db:
    db.executescript("""
    PRAGMA journal_mode=WAL;
    CREATE TABLE IF NOT EXISTS dialogue(s TEXT PRIMARY KEY, data TEXT);
    CREATE TABLE IF NOT EXISTS answers(s TEXT, r TEXT, proof TEXT, data TEXT, view TEXT, PRIMARY KEY(s,r));
    """)


def stay_awake():
    """A host may put a silent service to sleep, and the first request after that can fail. Costs no model calls."""
    domain = os.getenv("RAILWAY_PUBLIC_DOMAIN")
    while domain:
        time.sleep(180)
        link.request(f"https://{domain}/health", timeout=10)


@asynccontextmanager
async def lifespan(_):
    retrieval.kind()  # load the search before the first message, not during it
    model.keep_warm()
    Thread(target=stay_awake, daemon=True).start()
    yield


app = FastAPI(title="Hackcell", version="0.7", lifespan=lifespan)


class Turn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    session_id: str = Field(min_length=1, max_length=256)
    request_id: str = Field(min_length=1, max_length=256)
    account_token: str = Field(min_length=1, max_length=4096, repr=False)
    message: str = Field(max_length=100_000)


@app.exception_handler(RequestValidationError)
async def invalid(_, exc):
    return JSONResponse({"error": "invalid_request"}, status_code=400)


@app.get("/health")
def health():
    return {"status": "ok", "engine": "llm" if model.enabled() else "offline", "model": model.MODEL,
            "search": retrieval.kind(),
            "accounts": "local" if BASE.startswith(("http://127.0.0.1", "http://localhost")) else "organizer"}


def process(t, base):
    """The single assistant behind both /chat and the web interface. Returns (reply, view)."""
    s, r, started = t.session_id, t.request_id, time.monotonic()
    proof = hashlib.sha256(t.account_token.encode()).hexdigest()
    with locks[hash(s) % len(locks)], closing(sqlite3.connect(db_path, timeout=10)) as db:
        # A technical repeat carries the same token. The token itself is never stored.
        cached = db.execute("SELECT proof,data,view FROM answers WHERE s=? AND r=?", (s, r)).fetchone()
        if cached and cached[0] == proof:
            return json.loads(cached[1]), {**json.loads(cached[2]), "repeated": True}

        def call(path, data=None):
            left = 18.5 - (time.monotonic() - started)  # the whole turn must end within 20 s
            return link.request(base + path, data, t.account_token, max(1.0, min(4.0 if data is None else 6.0, left - (0 if data is None else 2))))

        code, account = call("/account")
        if code not in (200, 401):
            code, account = call("/account")
        if code != 200 or not isinstance(account, dict) or not account.get("account_id"):
            return answer("Hesabı yoxlaya bilmədim, əməliyyat aparılmadı. Bir az sonra yenidən cəhd edin."), {}
        row = db.execute("SELECT data FROM dialogue WHERE s=?", (s,)).fetchone()
        state = json.loads(row[0]) if row else {"account": account["account_id"]}
        if state["account"] != account["account_id"] or cached:
            return answer("Hesab bu söhbətə uyğun gəlmir. Yeni söhbət başladın."), {}

        def checkpoint():
            # Persist the consumed consent before any external write.
            with db:
                db.execute("INSERT OR REPLACE INTO dialogue VALUES (?,?)", (s, json.dumps(state)))

        text = t.message[:4000].replace(t.account_token, "[gizli]")
        if text.strip():
            result, trace = brain.handle(text, r, state, account, call, checkpoint, started)
        else:  # nothing to understand: ask, keep the dialogue as it is
            result, trace = answer("Mesaj boş gəldi. Nə ilə kömək edim?"), {"engine": "code", "action": "empty"}
        trace["ms"] = round((time.monotonic() - started) * 1000)
        view = {"card": trace.pop("card", None), "trace": trace, "offer": state.get("quote")}
        with db:
            db.execute("INSERT OR REPLACE INTO dialogue VALUES (?,?)", (s, json.dumps(state)))
            db.execute("INSERT INTO answers VALUES (?,?,?,?,?)", (s, r, proof, json.dumps(result), json.dumps(view)))
        print(json.dumps({"event": "turn", **{k: trace.get(k) for k in ("engine", "action", "ms")}}), flush=True)
        return result, view


@app.post("/chat")
def chat(t: Turn):
    try:
        return process(t, BASE)[0]
    except Exception as error:  # a broken turn must still be a valid, honest reply
        print(json.dumps({"event": "turn_failed", "type": type(error).__name__}), flush=True)
        return answer("Texniki çətinlik yarandı. Əməliyyatın nəticəsini hesabda yoxlayın və yenidən cəhd edin.", "HP-08")


# --- Web interface: same assistant, our own practice simulator, the token stays on the server ---

class UiTurn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    session_id: str | None = Field(default=None, max_length=256)
    fixture: str = "split"


pending, recent, ui_lock = {}, [], Lock()
UI_DAILY = int(os.getenv("AYLA_UI_DAILY", "100"))  # visitors of the public page must not spend the team's API credit


def visible(sid):
    code, report = request(PRACTICE + "/practice/report", {"session_id": sid}, timeout=3)
    if code != 200:
        return None
    a = report["state"]
    tariff = KB.get(a["tariff"], {}).get("title", a["tariff"])
    return {"tariff": tariff, "tariff_id": a["tariff"], "line": a["line_status"], "roaming": a["roaming_active"], "mobile_q": a["mobile_q"],
            "wallet_q": a["wallet_q"], "purchases": report["purchases"], "receipt": a["last_receipt"],
            "version": a["version"], "log": [e["event"] for e in report["events"]],
            "packs": [{**p, "gb": PACKS[p["pack_id"]][0], "days": PACKS[p["pack_id"]][1]} for p in a["packs"]]}


def ui_reply(turn):
    result, view = process(Turn(**turn), PRACTICE)
    offer = view.get("offer")
    if offer:
        gb, days, price = PACKS[offer["pack_id"]]
        offer = {"gb": gb, "days": days, "price_q": price, "mobile_q": offer["mobile_q"], "wallet_q": offer["wallet_q"]}
    return {"session_id": turn["session_id"], **result, "offer": offer, "card": view.get("card"), "trace": view.get("trace"),
            "repeated": view.get("repeated", False), "account": visible(turn["session_id"]),
            "sources": [{"id": i, "title": KB[i]["title"], "text": KB[i]["text"]} for i in result["source_ids"] if i in KB]}


@app.post("/ui/turn")
def ui_turn(t: UiTurn):
    if not PRACTICE:
        return JSONResponse({"error": "practice_disabled"}, status_code=404)
    with ui_lock:
        now = time.monotonic()
        recent[:] = [x for x in recent if now - x < 86400]
        if sum(now - x < 60 for x in recent) >= 20:
            return JSONResponse({"error": "too_many"}, status_code=429)
        if len(recent) >= UI_DAILY:
            return JSONResponse({"error": "daily_limit"}, status_code=503)
        recent.append(now)
    body = {"message": t.message}
    if t.session_id:
        body["session_id"] = t.session_id
    elif t.fixture in FIXTURES:
        body["fixture"] = t.fixture
    code, turn = request(PRACTICE + "/practice/turn", body, timeout=3)
    if code != 200:
        return JSONResponse({"error": "simulator"}, status_code=502)
    with ui_lock:
        pending[turn["session_id"]] = turn
        while len(pending) > 500:
            pending.pop(next(iter(pending)))
    return ui_reply(turn)


class UiRepeat(BaseModel):
    session_id: str = Field(max_length=256)


@app.post("/ui/repeat")
def ui_repeat(t: UiRepeat):
    """Resend the last request unchanged, as a network retry would."""
    turn = pending.get(t.session_id)
    return ui_reply(turn) if turn and PRACTICE else JSONResponse({"error": "no_turn"}, status_code=404)


@app.get("/")
def page():
    return FileResponse(HERE / "static" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/ui/preview")
def preview(fixture: str = "split"):
    """Read-only initial values for local practice. No token or session created."""
    if not PRACTICE or fixture not in FIXTURES:
        return JSONResponse({"error": "unavailable"}, status_code=404)
    a = json.loads((HERE / "accounts.json").read_text(encoding="utf-8"))[fixture]
    return {"tariff": KB.get(a["tariff"], {}).get("title", a["tariff"]), "tariff_id": a["tariff"],
            "line": a["line_status"], "roaming": a["roaming_active"],
            "mobile_q": a["mobile_q"], "wallet_q": a["wallet_q"], "purchases": 0,
            "packs": [{**p, "gb": PACKS[p["pack_id"]][0], "days": PACKS[p["pack_id"]][1]}
                      for p in a["packs"]]}


@app.get("/ui/budget")
def ui_budget(budget_q: int = Query(ge=100, le=20000), gb: int = Query(ge=0, le=200),
              minutes: int = Query(ge=0, le=10000), tariff: str = Query("", max_length=20)):
    """Budget planner: arithmetic over the base, no model and no account access."""
    result = budget.plan(budget_q, gb, minutes, tariff)
    shown = {i for k in ("cheapest", "largest", "keep", "closest") if result[k] for i in result[k]["source_ids"]}
    return {**result, "titles": {i: KB[i]["title"] for i in sorted(shown)}}
