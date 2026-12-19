"""HP-02, HP-04..07. All amounts in integer qəpik."""
from knowledge import answer

PACKS = {"NET-09": (2,7,400), "NET-01": (3,28,900), "NET-02": (6,28,1200)}


def money(q):
    return f"{q//100},{q%100:02d} AZN"


def balances(a):
    return f"Mobil balansınız {money(a['mobile_q'])}, pulqabınızda {money(a['wallet_q'])} var."


def blocked():
    return answer("Xətt birtərəfli bağlıdır. Paket almaq üçün ən azı 1 AZN yükləyin, sonra statusu və balansı yenidən yoxlayın.", "LINE-03","LINE-04")


def quote(a, state, pid, rid, buy):
    gb, days, price = PACKS[pid]
    desc = f"{gb} GB əlavə internet {days} gün üçün {money(price)}-dir. Avtomatik yenilənir. Tarifiniz dəyişmir."
    ids = [pid]
    if a["line_status"] != "active":
        return blocked()
    if a["packs"]:
        last = a["packs"][-1]
        if last["pack_id"] not in PACKS:
            return answer("Cari paketin şərtləri məlum deyil. Alış aparılmadı.", "HP-04")
        if PACKS[last["pack_id"]][0] > gb:
            ids.append("NET-24")
            if last["used_pct"] < 95:
                return answer(f"Daha kiçik paket üçün ən azı 95% istifadə lazımdır. Hazırda {last['used_pct']}% istifadə edilib. Alış mümkün deyil.", "NET-24")
            desc += f" İstifadə {last['used_pct']}% olduğu üçün 95% şərti ödənir."
        desc += " Əvvəlki paket müddəti bitənədək qalır, yalnız sonuncu paket yenilənəcək."
        ids.append("NET-25")
    advice = budget_advice(a,state,pid,buy)
    if advice:
        return advice
    mobile = min(a["mobile_q"], price)
    wallet = price - mobile
    if not buy:
        state["alternative"] = pid
        split = f" Mobil balansdan {money(mobile)}"
        if wallet:
            split += f", razılığınızla pulqabından {money(wallet)}"
            ids.append("HP-05")
        return answer(desc + " Hazırkı hesabınızla almaq mümkündür." + split + " ödənər. Hələ ödəniş edilməyib. Təklifi hazırlayım?", *ids)
    state["quote"] = dict(quote_request_id=rid, pack_id=pid, version=a["version"],
                          mobile_q=mobile, wallet_q=wallet)
    return answer(f"{desc} Bu alış üçün mobil balansdan {money(mobile)}, pulqabından {money(wallet)} tutulacaq. Təsdiq edirsiniz?", *ids, *(["HP-05"] if wallet else []))


def reconcile(state, account):
    q = state["uncertain"]
    receipt = account.get("last_receipt") or {}
    if (receipt.get("quote_request_id") == q["quote_request_id"]
            and receipt.get("pack_id") == q["pack_id"]
            and receipt.get("paid_mobile_q") == q["mobile_q"]
            and receipt.get("paid_wallet_q") == q["wallet_q"]):
        del state["uncertain"]
        return answer(f"{PACKS[q['pack_id']][0]} GB əlavə paket aktivləşdirildi. " + balances(account))
    return answer("Nəticəni təsdiqləyə bilmirəm. Təkrar ödəniş etməyəcəyəm. Onlayn dəstəkdə “Operator” yazın. Xülasə — paket alışının qəbzi yoxlanmalıdır.", "HP-07","HP-08","SUP-01")


def settled(state, account):
    """Called on a later turn: the old token is dead, so the old request can no longer land.

    Same version and no matching receipt therefore proves that nothing was charged.
    Returns None while the outcome is still unknown.
    """
    q = state["uncertain"]
    if account.get("version") == q["version"]:
        del state["uncertain"]
        return answer("Yoxladım — əvvəlki alış baş tutmayıb, pul tutulmayıb.", "HP-07")
    result = reconcile(state, account)
    return None if "uncertain" in state else result


def confirm(q, a, state, call, checkpoint):
    if not q:
        return answer("Hazırda qüvvədə olan təklif yoxdur. Yeni təklif istəyirsiniz?")
    if a["line_status"] != "active":
        return blocked()
    price = PACKS[q["pack_id"]][2]
    if (a["version"] != q["version"] or min(price,a["mobile_q"]) != q["mobile_q"]
            or a["wallet_q"] < q["wallet_q"]):
        return answer("Hesab dəyişib. Köhnə təklif ləğv olundu. Yeni təklif alın.", "HP-06")
    state["uncertain"] = q
    checkpoint()
    code, body = call("/activate", q)
    if code in (400,401,409,422):
        del state["uncertain"]
        return answer("Alış rədd edildi. Ödəniş baş tutmadı. Yenidən almaq üçün yeni təklif və təsdiq lazımdır.", "HP-06","HP-07")
    updated = body.get("account") if code == 200 and isinstance(body,dict) else None
    if not updated:
        status, updated = call("/account")
        if status != 200:
            updated = {}
    return reconcile(state,updated)


def budget_advice(a, state, pid, buy=False):
    """Read-only eligibility check. Never creates a quote or changes the requested volume."""
    if a["line_status"] != "active":
        return blocked()
    gb, days, price = PACKS[pid]
    cap = state.get("budget")
    mobile = a["mobile_q"]
    wallet = a["wallet_q"] if state.get("wallet",True) else 0
    available = mobile + wallet
    last = a["packs"][-1] if a["packs"] else None
    if last and last["pack_id"] not in PACKS:
        return answer("Cari paket üzrə keçid şərtlərini yoxlamaq mümkün olmadı.","HP-04")

    def restricted(volume):
        return last and volume < PACKS[last["pack_id"]][0] and last["used_pct"] < 95

    if restricted(gb):
        return answer(f"Daha kiçik paket üçün ən azı 95% istifadə lazımdır. İndi {last['used_pct']}% istifadə edilib.", "NET-24")
    ids = [pid]
    parts = [f"{gb} GB paketi {days} gün üçün {money(price)}-dir. Avtomatik yenilənir."]
    over = cap is not None and price > cap
    if over:
        parts.append(f"Büdcənizi {money(price-cap)} aşır.")
    elif price > available:
        if cap is not None:
            parts.append(f"Bu məbləğ büdcənizə uyğundur.")
        if state.get("wallet",True):
            parts.append(f"Mobil balansınızda {money(mobile)}, pulqabınızda {money(wallet)} var.")
        else:
            parts.append(f"Pulqabından istifadə etmədən mobil balansınızda {money(mobile)} var.")
        parts.append(f"Alış üçün {money(price-available)} çatmır.")
        if wallet:
            ids.append("HP-05")
    else:
        return None
    if buy:
        parts.append("Ödəniş edilmədi.")

    options = [(v,p,k) for k,(v,d,p) in PACKS.items()
               if d==days and v<gb and p<=available and (cap is None or p<=cap)
               and v>=state.get("min_gb",0) and not restricted(v)]
    if options:
        v,p,key=max(options)
        if over:  # inside the budget: the price is what was asked for
            ids.append(key)
            parts.append(f"Eyni müddətə {v} GB paketini {money(p)}-ə seçə bilərsiniz.")
            if p>mobile:
                ids.append("HP-05")
                parts.append(f"Razılığınızla {money(p-mobile)} pulqabından ödənə bilər.")
        else:
            parts.append(f"Vəsaitiniz eyni müddətə {v} GB paketinə çatır.")
        if last and v<PACKS[last["pack_id"]][0]:
            ids.append("NET-24")
        parts.append("Şərtlərini və ödəniş bölgüsünü göstərim?")
        state["alternative"]=key
    elif over:
        parts.append("Büdcəni və ya müddəti dəyişmək istəyirsiniz?")
    else:
        parts.append("Başqa müddət və ya həcm uyğundursa, yazın.")
    return answer(" ".join(parts),*ids)
