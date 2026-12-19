"""The model interprets, this file decides.

A purchase needs all of: an offer shown in the previous reply, a clear consent, no new
condition or question in the same message, and an unchanged account (payment.confirm).
"""
import re
import time
import charges
import manager
import model
import retrieval
from budget import TARIFFS
from pairs import mismatch
from knowledge import KB, answer
from payment import PACKS, balances, budget_advice, confirm, money, quote, reconcile, settled

HISTORY = 10
NO_OFFER = "Hazırda qüvvədə olan təklif yoxdur, yeni ödəniş edilmədi. Hansı paketi istədiyinizi yazın, yeni təklif hazırlayım."
AMOUNT = re.compile(r"(\d+(?:[.,]\d{1,2})?)\s*(?:AZN|manat|₼)", re.I)
CODE = re.compile(r"\*\d[\d*]*#?")
MISSING = answer("Dəqiq məlumatı bilik bazasında təsdiqləyə bilmədim. Onlayn dəstəkdə “Operator” yazın.", "SUP-01", "HP-08")


def status(account, state, pack_id):
    """One line per pack, computed here so that the model never does arithmetic."""
    probe = {k: state[k] for k in ("wallet", "budget", "min_gb") if k in state}
    gb, days, price = PACKS[pack_id]
    refusal = budget_advice(account, probe, pack_id)
    mobile = min(account["mobile_q"], price)
    twin = [f"{KB[k]['title']} ({k}): {t[2]} gün, {money(t[3])}" for k, t in TARIFFS.items() if t[0] == gb * 1000]
    return {"hecm": f"{gb} GB", "muddet": f"{days} gün", "qiymet": money(price), "avtomatik_yenilenir": True,
            "veziyyet": re.sub(r"\s*[^.?!]*\?", "", refusal["reply"]) if refusal else
            f"almaq olar: mobil balansdan {money(mobile)}, pulqabından {money(price-mobile)}",
            **({"eyni_hecmli_tarif": twin[0]} if twin else {})}


def facts(account, state):
    offer, receipt = state.get("quote"), account.get("last_receipt")
    return {
        "hesab": {"tarif": KB[account["tariff"]]["title"] if account["tariff"] in KB else account["tariff"],
                  "tarif_kodu": account["tariff"],
                  "xett": "açıq" if account["line_status"] == "active" else "birtərəfli bağlı",
                  "rominq": "aktiv" if account["roaming_active"] else "bağlı",
                  "mobil_balans": money(account["mobile_q"]), "pulqabi": money(account["wallet_q"]),
                  "elave_paketler": [{"paket": f"{PACKS[p['pack_id']][0]} GB" if p["pack_id"] in PACKS else p["pack_id"],
                                      "istifade_faizi": p["used_pct"], "avtomatik_yenilenir": p["auto_renew"]}
                                     for p in account["packs"]],
                  "son_alis": f"{PACKS[receipt['pack_id']][0]} GB" if receipt else None},
        "paketler": {k: status(account, state, k) for k in PACKS},
        "aktiv_teklif": {"pack_id": offer["pack_id"], "mobil": money(offer["mobile_q"]),
                         "pulqabi": money(offer["wallet_q"])} if offer else None,
        "yaddas": {k: state[k] for k in ("gb", "min_gb", "days", "budget", "wallet") if k in state}}


def remember(state, c):
    if c.gb:
        state["gb"] = c.gb
        state.pop("min_gb", None)
    if c.min_gb:
        state["min_gb"] = c.min_gb
    if c.days:
        state["days"] = c.days
    if c.budget_removed:
        state.pop("budget", None)
    elif c.budget_qepik is not None and c.budget_qepik >= 0:
        state["budget"] = c.budget_qepik
    if c.wallet_allowed is not None:
        state["wallet"] = c.wallet_allowed


def join(*results):
    """Keep each part's own evidence, drop empty parts."""
    results = [r for r in results if r and r["reply"].strip()]
    return answer(" ".join(r["reply"].strip() for r in results), *[i for r in results for i in r["source_ids"]])


def verified(reading, account, state, message, history, seen=None):
    """Evidence must be among the sections the model was shown, and codes and amounts copied from them. Returns (result, problem)."""
    shown = {k: KB[k] for k in (seen or KB)}
    ids = [i for i in dict.fromkeys(reading.source_ids) if i in shown][:5]
    reply = re.sub(r"\s*\[[A-Z]+-\d+\]", "", reading.reply).strip()
    problem = None
    for code in CODE.findall(reply):
        if any(code in KB[i]["text"] for i in ids):
            continue
        owners = [k for k, v in shown.items() if code in v["text"]]
        if not owners:
            problem = f"unknown code {code}"
        elif len(owners) == 1:
            ids.append(owners[0])
    # Amounts may come from any price in the shown sections, any number in the cited sections, the account or the dialogue.
    near = " ".join([KB[i]["text"] for i in ids] + [balances(account), message] + [" ".join(h) for h in history[-8:]]
                    + [status(account, state, k)["veziyyet"] for k in PACKS])
    numbers = {float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d{1,2})?", near)} | {
        float(n.replace(",", ".")) for v in shown.values() for n in AMOUNT.findall(v["text"])}
    base = {p / 100 for _, _, p in PACKS.values()} | {account["mobile_q"] / 100, account["wallet_q"] / 100} | {
        float(n.replace(",", ".")) for n in AMOUNT.findall(reply + " " + message)} & numbers
    derived = {round(abs(a + sign * b), 2) for a in base for b in base for sign in (1, -1)}
    derived |= {round(b * k, 2) for b in base for k in range(2, 32)}
    for raw in AMOUNT.findall(reply):
        value = float(raw.replace(",", "."))
        if value not in numbers | derived:
            problem = f"unknown amount {raw}"
    return answer(reply, *ids), problem or mismatch(reply)


def restate(state, rid):
    """A side question keeps the offer alive only by showing all of its terms again."""
    q = state["quote"]
    q["quote_request_id"] = rid
    gb, days, price = PACKS[q["pack_id"]]
    return answer(f"Təklif qüvvədədir — {gb} GB, {days} gün, {money(price)}, avtomatik yenilənir. Mobil balansdan "
                  f"{money(q['mobile_q'])}, pulqabından {money(q['wallet_q'])} tutulacaq. Təsdiq edirsiniz?", q["pack_id"], "HP-06")


def decide(r, rid, state, account, call, checkpoint, said):
    offer = state.get("quote")
    wallet_ban = r.conditions.wallet_allowed is False
    remember(state, r.conditions)
    pack = r.pack_id if r.pack_id in PACKS else None
    action = r.action

    if action == "confirm" and offer:
        if (r.consent == "clear" and not r.new_condition and not r.asks_question and not wallet_ban
                and pack in (None, offer["pack_id"])):
            state.pop("quote")
            state["uncertain_at"] = rid
            result = confirm(offer, account, state, call, checkpoint)
            receipt = "aktivləşdirildi" in result["reply"]
            if receipt:
                for key in ("gb", "min_gb", "days", "budget", "alternative"):
                    state.pop(key, None)
            return result
        # Consent mixed with a change is a new request; anything vague only repeats the offer.
        if r.new_condition or wallet_ban or pack not in (None, offer["pack_id"]):
            action, pack = "offer", pack or offer["pack_id"]
        else:
            return join(said, restate(state, rid))
    if action == "confirm":
        alternative = state.pop("alternative", None)
        if alternative and r.consent == "clear":
            return quote(account, state, alternative, rid, True)
        return join(said, answer(NO_OFFER))

    keep = offer and action in ("answer", "check", "charge") and r.keep_offer and not r.new_condition and not wallet_ban
    if not keep:
        state.pop("quote", None)
    state.pop("alternative", None)
    void = ""
    if offer and wallet_ban:
        void = "Pulqabınıza toxunmayacağam, əvvəlki təklif ləğv edildi. "
        if action in ("cancel", "answer"):
            if action == "answer":
                said = None
            action, pack = "check", pack or offer["pack_id"]

    if action == "cancel":
        return join(answer("Alış dayandırıldı, ödəniş edilmədi." if not offer else
                           "Təklif ləğv edildi, ödəniş edilmədi.", "HP-06"), said)
    if action == "charge":
        result = join(said, charges.explain(r.charge.amount_qepik, r.charge.period, account))
    elif action in ("offer", "check") and pack:
        result = quote(account, state, pack, rid, action == "offer")
        result = join(said, answer(void + result["reply"], *result["source_ids"]))
    elif said and said["reply"]:
        result = join(answer(void), said)
    else:
        result = answer(void + "Neçə GB və neçə gün üçün internet istəyirsiniz? Büdcəniz nə qədərdir?")
    return join(result, restate(state, rid)) if keep and "quote" in state else result


def ask(message, history, context, started):
    """A fast failure (rate limit, dropped connection) gets one more try inside the same time budget."""
    try:
        return model.read(message, history, context, started)
    except model.Unavailable as error:
        if str(error) in ("offline", "time", "AuthenticationError", "BadRequestError", "PermissionDeniedError", "NotFoundError"):
            raise
        time.sleep(.4)
        return model.read(message, history, context, started)


def handle(message, rid, state, account, call, checkpoint, started=None):
    """Returns (public reply, trace for the team's own interface)."""
    started = started or time.monotonic()
    history = state.setdefault("history", [])
    note, trace = None, {"engine": "llm", "model": model.MODEL}
    if "uncertain" in state:
        # The same request may still be in flight; only a later turn can rule a charge out.
        done = settled(state, account) if state.get("uncertain_at") != rid else None
        if done is None:
            return reconcile(state, account), {"engine": "code", "action": "recovery"}
        note = done
    message = model.hide(message)
    try:
        found = retrieval.select(message, history, account, state.get("cited", ()))
        context = {"bolmeler": retrieval.lines(found), **facts(account, state)}
        reading = ask(message, history, context, started)
        wanted = reading.search.strip()[:200]
        if wanted and reading.action in ("answer", "check", "offer"):
            # The model saw that the fact is missing and named it in clean Azerbaijani: search once more, then answer.
            more = retrieval.again(wanted, account, state.get("cited", ()))
            wider = list(dict.fromkeys(more + found))
            context = {**context, "bolmeler": retrieval.lines(wider), "axtarildi": True}
            try:
                reading, found = model.read(message, history, context, started), wider
                trace["search"] = wanted
            except model.Unavailable:  # no time left: what was understood stays valid, the missing fact goes to support
                pass
        trace.update(sections=found, always=len(retrieval.HOT), total=len(retrieval.KB))
        seen = retrieval.shown(found)
        said, problem = verified(reading, account, state, message, history, seen)
        if problem:
            print('{"event":"unverified_reply"}', flush=True)
            if "search" not in trace:  # the model may have known a fact it was not shown: look for its section
                more = retrieval.select(f"{message} {reading.reply}"[:400], (), account, state.get("cited", ()), retrieval.WIDE)
                found = list(dict.fromkeys(more + found))
                context = {**context, "bolmeler": retrieval.lines(found), "axtarildi": True}
                trace["sections"], seen = found, retrieval.shown(found)
            reading = model.read(message, history, {**context, "yoxlama": f"Əvvəlki cavab keçmədi ({problem}). "
                                 "Yalnız bazada və hesabda olan məbləğ və kodları yaz."}, started)
            said, problem = verified(reading, account, state, message, history, seen)
            if problem:
                said = MISSING
        if reading.action == "answer" and not said["reply"]:
            said = MISSING
        trace.update(action=reading.action, consent=reading.consent, new_condition=reading.new_condition,
                     pack=reading.pack_id)
        result = decide(reading, rid, state, account, call, checkpoint, said)
        if reading.action == "charge" and reading.charge.amount_qepik:
            state["charge"] = [reading.charge.amount_qepik, reading.charge.period]
            trace["card"] = charges.card(*state["charge"], account)
        elif reading.action == "answer":
            services = charges.narrowed(state.get("charge"), account, result["reply"], result["source_ids"])
            if services:
                trace["card"] = charges.card(*state["charge"], account, services)
        else:
            state.pop("charge", None)
        state["cited"] = list(dict.fromkeys([i for i in result["source_ids"] if i not in retrieval.HOT] + state.get("cited", [])))[:4]
        if note and reading.action == "confirm":
            result = None
    except model.Refused:
        state.pop("quote", None)
        trace["action"] = "refused"
        result = answer("Bu istəyə kömək edə bilmərəm. Öz nömrənizin balansı, paketləri və tarifi barədə soruşa bilərsiniz.", "HP-03")
    except model.Unavailable as reason:
        trace = {"engine": "offline", "action": "local", "reason": str(reason)}
        charge, found = charges.spot(message), charges.by_sender(state.get("charge"), account, message)
        if charge or found:
            charge = list(charge or state["charge"])
            found = None if charge != state.get("charge") else found
            state["charge"] = charge
            state.pop("quote", None)
            state.pop("alternative", None)
            state["phase"] = "idle"
            trace["action"] = "charge"
            trace["card"] = charges.card(*charge, account, found)
            result = charges.explain(*charge, account, found)
        else:
            result = manager.handle(message, rid, state, account, call, checkpoint)
    if trace["engine"] == "llm":  # keep the local engine able to take over in the next turn
        state["phase"] = ("awaiting_confirmation" if "quote" in state else
                          "recommendation" if state.get("alternative") else "idle")
    result = join(note, result)
    history = state.setdefault("history", [])
    history.append([message, result["reply"]])
    del history[:-HISTORY]
    return result, trace
