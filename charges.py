"""Pulum hara gedir? (charge detective): which known subscriptions add up to the amount the customer sees?

Every price and stop code is copied from the knowledge base section named in `src`.
The account has no charge history, so the result is always worded as a possibility.
"""
import re
from itertools import combinations
from knowledge import answer, norm
from payment import money

# name, price (qəpik), period, how to stop, sources, provider
SERVICES = [
    ("İnanırsan İnanmırsan", 35, "daily", "6000-ə “stop oyun”", ("VAS-03",), "BG"),
    ("Balans Oyunu", 35, "daily", "4000-ə “stop mentiq”", ("VAS-04",), "BG"),
    ("Hesablama", 25, "daily", "3000-ə “stop”", ("VAS-03",), "BG"),
    ("Krossvord", 25, "daily", "7117-yə “stop krossvord”", ("VAS-03",), "BG"),
    ("Səs dəyişmə", 15, "daily", "5775-ə “Stop ses”", ("VAS-06",), None),
    ("Tapmaca", 20, "daily", "4404-ə “Stop Tapmaca”", ("VAS-06",), None),
    ("Oxuman", 30, "daily", "2404-ə “stop oxuman”", ("VAS-06",), None),
    ("Tap Qazan", 21, "daily", "9009-a “Stop”", ("VAS-07",), None),
    ("Foto Priz", 21, "daily", "2300-a “Stopf”", ("VAS-07",), None),
    ("ZuniGames", 15, "daily", "7557-yə “Stop”", ("VAS-07",), None),
    ("SMS Balans", 20, "daily", "8008-ə “Stop”", ("VAS-08",), "INTELLIC"),
    ("az.trainbrain.online", 40, "daily", "4051-ə “STOP”", ("VAS-10",), "BEAT"),
    ("LikemeChat", 40, "daily", "4050-yə “STOP”", ("VAS-10",), "BEAT"),
    ("videoaz.online", 45, "daily", "4053-ə “STOP”", ("VAS-10",), "BEAT"),
    ("musicaz.online", 45, "daily", "4052-yə “STOP”", ("VAS-10",), "BEAT"),
    ("Rusça Danış", 9, "daily", "7048-ə “STOP RUS”", ("VAS-12",), "INFOCELL"),
    ("MobiClub", 61, "daily", "9858-ə “STOP”", ("VAS-13",), None),
    ("Söz oyunu", 27, "daily", "9606-ya “STOP”", ("VAS-14",), "LSIM"),
    ("Brandsbox", 118, "monthly", "2222-yə “STOP”", ("VAS-15",), None),
    ("Kinon", 40, "daily", "*340# kodu", ("KIN-01", "KIN-04"), None),
    ("Kinon", 599, "monthly", "*340# kodu", ("KIN-01", "KIN-04"), None),
    ("Kinon Plus", 100, "daily", "*130# kodu", ("KIN-01", "KIN-04"), None),
    ("Kinon Plus", 1590, "monthly", "*130# kodu", ("KIN-01", "KIN-04"), None),
    ("Viju", 399, "monthly", "*760# kodu", ("KIN-05",), None),
    ("Premier", 299, "monthly", "*720# kodu", ("KIN-05",), None),
    ("Setanta Sports + TV", 1099, "monthly", "*872# kodu", ("KIN-06",), None),
    ("Yandex Plus", 25, "daily", "*504# kodu", ("YAN-02", "YAN-06"), None),
    ("Yandex Plus", 399, "monthly", "*503# kodu", ("YAN-02", "YAN-06"), None),
    ("350 MB günlük internet", 99, "daily", "*100*00# kodu (qalıq müddətin sonunadək qalır)", ("NET-12", "NET-14"), None),
    ("1,5 GB günlük internet", 199, "daily", "*100*00# kodu (qalıq müddətin sonunadək qalır)", ("NET-13", "NET-14"), None),
]
STOP_ALL = {"BG": ("BG Mobile", "4027-yə pulsuz “STOP”", "VAS-02"),
            "INTELLIC": ("Intellic", "4011-ə pulsuz “STOP”", "VAS-05"),
            "BEAT": ("Beat Media", "4026-ya pulsuz “STOP”", "VAS-09"),
            "INFOCELL": ("InfoCELL", "7023-ə “STOP” (0,03 AZN)", "VAS-12"),
            "LSIM": ("Lsim", "4016-ya pulsuz “STOP”", "VAS-14")}
PER_USE = {15: ("2112 və ya *111*1*7# ilə hər balans sorğusu", "BAL-02"),
           10: ("*1111-ə hər zəng", "SUP-02"),
           2: ("1005 nömrəsinə SMS", "BAL-03")}
LIMIT = 4


def candidates(amount, period, tariff=None):
    """Smallest explanation first: one service, then two, then three."""
    pool = [s for s in SERVICES if period not in ("daily", "monthly") or s[2] == period]
    if tariff == "DM-01" and period != "monthly":
        pool.append(("DigiMax Günlük tarifi", 100, "daily", "başqa tarifə keçid", ("DM-01", "GEN-02"), None))
    for size in (1, 2, 3):
        found = [c for c in combinations(pool, size)
                 if sum(s[1] for s in c) == amount and len({s[0] for s in c}) == size
                 and len({s[2] for s in c}) == 1]
        if found:
            # Combinations from one provider come first: a single STOP settles them.
            same = [c for c in found if len({s[5] for s in c}) == 1 and c[0][5]]
            return same or found
    return []


def projection(amount, period):
    """(30 days or one month, one year) in qepik."""
    return (amount * 30, amount * 365) if period == "daily" else (amount, amount * 12)


def how(stop):
    """Splits a stop instruction into what the customer has to copy."""
    sms = re.search(r"(\d{4})-\w+[^“]*“(.+?)”", stop)
    if sms:
        return {"to": sms[1], "copy": sms[2]}
    code = re.search(r"\*[\d*]+#", stop)
    return {"to": None, "copy": code[0]} if code else {"to": None, "copy": None}


def card(amount, period, account, only=None):
    """The same finding as data for the web page; `only` is the service the customer has identified."""
    found = candidates(amount, period, account.get("tariff")) if amount and amount > 0 else []
    if only:
        found = [c for c in found if len(c) == 1 and c[0][0] == only]
    if not found:
        return None
    shown = found[:LIMIT if len(found[0]) == 1 else 2]
    services = {s[0]: s for combo in shown for s in combo}
    period = shown[0][0][2]
    month, year = projection(amount, period)
    owners = {s[5] for s in services.values()}
    owner = STOP_ALL.get(owners.pop()) if len(owners) == 1 else None
    return {"amount_q": amount, "period": period, "month_q": month, "year_q": year, "together": len(found[0]) > 1,
            "more": len(found) - len(shown), "certain_name": bool(only),
            "options": [[{"name": s[0], "price_q": s[1], "stop": s[3], **how(s[3])} for s in combo] for combo in shown],
            "all": {"provider": owner[0], "stop": owner[1], **how(owner[1])} if owner else None}


def narrowed(charge, account, reply, ids):
    """Which single candidate did the follow-up settle on? Needs both its name and its section in the reply."""
    if not charge:
        return None
    singles = [c[0] for c in candidates(*charge, account.get("tariff")) if len(c) == 1]
    named = [s[0] for s in singles if s[0] in reply and set(s[4]) & set(ids)]
    return named[0] if len(named) == 1 else None


def by_sender(charge, account, message):
    """Outage fallback only: the customer names the sender number or the service itself."""
    if not charge:
        return None
    text = norm(message)
    hits = [c[0][0] for c in candidates(*charge, account.get("tariff")) if len(c) == 1 and
            (norm(c[0][0]) in text or (how(c[0][3])["to"] or "-") in re.findall(r"\d+", text))]
    return hits[0] if len(hits) == 1 else None


def explain(amount, period, account, only=None):
    if not amount or amount < 0:
        return answer("Hər dəfə nə qədər məbləğ çıxır və bu hər gün, yoxsa ayda bir dəfə olur?")
    found = candidates(amount, period, account.get("tariff"))
    use = PER_USE.get(amount) if period != "monthly" and not only else None
    if only:
        found = [c for c in found if len(c) == 1 and c[0][0] == only]
    if not found and not use:
        return answer(f"{money(amount)} bilik bazasındakı abunə qiymətlərinə uyğun gəlmir, səbəbini təxmin etməyəcəyəm. "
                      "Çıxılma ilə bağlı SMS-dəki xidmət adını yazın və ya onlayn dəstəkdə “Operator” yazın. "
                      f"Xülasə — balansımdan {money(amount)} çıxılır, səbəbini yoxlayın.", "SUP-01", "HP-08")
    parts, ids = [], []
    if found:
        size = len(found[0])
        shown = found[:LIMIT if size == 1 else 2]
        names = "; ".join(" + ".join(f"{s[0]} ({money(s[1])})" for s in combo) for combo in shown)
        more = f" və daha {len(found)-len(shown)} variant" if len(found) > len(shown) else ""
        parts.append(f"{money(amount)} məbləği bu {'xidmətlə' if size == 1 else 'birləşmə ilə'} üst-üstə düşür — {names}{more}."
                     if len(found) == 1 else f"{money(amount)} üçün mümkün variantlar — {names}{more}.")
        services = {s[0]: s for combo in shown for s in combo}
        if len(services) <= LIMIT:
            parts.append("Dayandırmaq üçün " + ", ".join(f"{n} üzrə {s[3]}" for n, s in services.items()) + ".")
        ids += [i for s in services.values() for i in s[4]]
        owners = {s[5] for s in services.values()}
        if len(owners) == 1 and (owner := owners.pop()) and (only or len(services) > 1):
            name, stop, src = STOP_ALL[owner]
            parts.append(f"{name} şirkətinin bütün xidmətlərini birdən dayandırmaq üçün {stop} göndərin." if only else
                         f"Hamısı {name} xidmətidir, {stop} göndərmək onların hamısını dayandırır.")
            ids.append(src)
        month, year = projection(amount, shown[0][0][2])
        parts.append(f"Dayandırılmasa, 30 gündə {money(month)}, ildə {money(year)} edir." if shown[0][0][2] == "daily" else
                     f"Dayandırılmasa, ildə {money(year)} edir.")
    if use:
        parts.append(f"Həmçinin {use[0]} {money(amount)}-dir.")
        ids.append(use[1])
    parts.append("Hesabda çıxılma tarixçəsi görünmür, ona görə bu, ehtimaldır."
                 + ("" if only else " Çıxılma SMS-ində hansı xidmətin adı və ya nömrə yazılıb?"))
    return answer(" ".join(parts), *ids)


def spot(message):
    """Outage fallback only: (amount in qepik, period) when the text reports a recurring charge, else None."""
    text = norm(message)
    period = ("daily" if re.search(r"her ?gun|gundelik|gunde\b", text) else
              "monthly" if re.search(r"her ?ay|ayliq|ayda\b", text) else None)
    amount = re.search(r"(\d+)(?:[.,](\d{1,2}))?\s*(qepik|azn|manat)", text)
    if not period or not amount or not re.search(r"\b(gedir|cixir|cixilir|tutulur|silinir|azalir)", text):
        return None
    whole, part, unit = amount.groups()
    return int(whole) if unit == "qepik" else int(whole) * 100 + int((part or "0").ljust(2, "0")), period
