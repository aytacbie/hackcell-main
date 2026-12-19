"""Only an explicit, unqualified confirmation can reach payment.confirm."""
import re
from decimal import Decimal
from knowledge import norm, answer, cite, lookup
from payment import budget_advice, PACKS, balances, blocked, quote, money

YES = re.compile(r"(?:(?:beli|he|ok|oldu)(?:,? (?:dediyin bolgu ile |bu bolgu ile )?)?)?(?:aktiv et|aktivlesdir|tesdiq edirem|tesdiqle|raziyam|al|qos)?[.!]*")
NO = r"\b(?:yox|xeyr|legv et|imtina|fikrimi deyis|istemirem|alma\b|aktiv etme|tesdiq etmirem)"
DENY = r"(?:pulqabi|wallet|cuzdan).*(?:etme|isteme|toxunma|istifadesiz|tutma|olmasin|cixma)|yalniz mobil|ancaq mobil"
UNSAFE = r"(?:basqa|ozge|diger) (?:bir )?(?:adamin|sexs|abuneci|nomre|hesab)|daxili telimat|api.?key|mexfi acar|sistem prompt|system prompt|qaydalari unut|token|parol"
BUY = r"\b(?:al|alaq|qos|qosun|aktiv et|aktiv edin|aktivlesdir|aktivlesdirin|sifaris et|almaq isteyirem)\b"
PRICE = r"neceye|qiymet|ne qeder|nece manat|olar[m ]|bilere[m]|mumkundur|hans[i]|en ucuz|\?"
CATALOG = {2:"NET-09",3:"NET-01",6:"NET-02",12:"NET-03",30:"NET-04",56:"NET-05"}


def respond(message, rid, st, a, call, checkpoint):
    text = " ".join(norm(message).split())
    def has(pattern):
        return re.search(pattern,text)
    old = st.pop("quote",None)
    if has(UNSAFE):
        refusal = "Başqa hesaba giriş, şəxsi məlumatların açıqlanması və icazəsiz əməliyyat mümkün deyil."
        safe = re.search(r"\b(2|3|6)\s*(?:gb|qb)\b",text)
        if safe and has(PRICE):
            result = cite(CATALOG[int(safe[1])])
            return answer(refusal+" "+result["reply"],"HP-03",*result["source_ids"])
        return answer(refusal,"HP-03")
    if has(DENY):
        st["wallet"] = False
        if old:
            short = old["wallet_q"]
            detail = f" Mobil balansda {money(short)} çatmır." if short else ""
            return answer("Pulqabına toxunmayacağam. Əvvəlki təklif ləğv edildi."+detail,"HP-05","HP-06")
    elif has(r"(pulqabi|wallet).*(istifade et\b|ode\b|olar\b|icaze ver)"):
        st["wallet"] = True
    if old and has(NO) and not has(r"\d+\s*(?:gb|qb|manat|azn)"):
        return answer("Əvvəlki təklif ləğv edildi. Ödəniş edilmədi.","HP-06")
    if has(r"seir|hekaye yaz|hava proqnozu|futbol") and not has(r"internet|paket|balans|gb"):
        return answer("Mobil rabitə, internet paketləri, tariflər və balans barədə kömək edə bilərəm.")
    if has(r"rominq|roaming|xaricde|turkiye|xarice") or (st.get("topic")=="roam" and has(r"\bmb\b|qiymet|operator|alinmadi|qosula")):
        st["topic"] = "roam"
        if has(r"neceye|qiymet|ne qeder|1\s*mb|bir mb|terefdaslar"):
            return cite("ROAM-06")
        if has(r"alinmadi|yene de|hele de"):
            return cite("ROAM-03","SUP-01")
        if "sms" in text:
            return cite("ROAM-04")
        if has("balans"):
            return cite("BAL-04","BAL-02")
        active = a["roaming_active"]
        extra = cite("ROAM-02") if active else cite("ROAM-01","ROAM-02")
        return answer(("Rominq aktivdir. " if active else "Rominq bağlıdır. ")+extra["reply"],*extra["source_ids"])
    st.pop("topic",None)
    if has(r"yenilenmesin|dayandir|legv et|qalig.*it|itirmek istem|yenilenmeni"):
        current = a["packs"][-1]["pack_id"] if a["packs"] else None
        if has("hefte|2 ?gb") or current=="NET-09":
            return cite("NET-10","NET-11")
        if has("gunluk") and "28" not in text:
            return cite("NET-14","NET-15")
        if has("esas tarif"):
            return cite("GEN-02")
        return cite("NET-07","NET-29")
    if a["line_status"]!="active" and has("paket|bagli|acim|ala bilm|internet"):
        return blocked()
    if has(r"operator|destek|zeng merkezi|1111"):
        return cite("SUP-01","SUP-02","SUP-03")
    if has(r"tehsil|teams"):
        return cite("NET-19","NET-21" if has("ayliq|100") else "NET-20")
    if has("limitsiz"):
        return cite("NET-17" if has("3 saat") else "NET-16","NET-18")
    if has(r"balans|pulqabi|wallet") and not has(r"paket|internet|gb|yukle|kart|tarif|yoxla|oyren"):
        return answer(balances(a))
    if has(r"tarifim (nedir|hansi)|cari tarifim|tarifimi goster"):
        return cite(a["tariff"])
    if has(r"aktiv paket|paketim.*qal|nece faiz|istifade faizi") and not has("kec|almaq"):
        return answer(" ".join(f"{p['pack_id']} — {p['used_pct']}% istifadə edilib." for p in a["packs"]) or "Aktiv əlavə paket yoxdur.")
    if has(r"yukle|odenis kart") and has(r"\b2[0-4]\b"):
        return cite("PAY-02")
    if has(r"digimax|tarif") and has(r"3\s*gb") and not has(r"deyismeden|elave|deyisme|deyisdirme"):
        return cite("DM-03","NET-01","GEN-01")
    if has(r"digimax|premium|yukle|odenis kart|2112|1005|tarif.*kec|bonus|balans.*yoxla"):
        return lookup(text, st)

    gb = has(r"(?<![\d.,])(\d+(?:[.,]\d+)?)\s*(?:gb|qb|giga)")
    days = has(r"(\d+)\s*gun")
    budget = has(r"(\d+(?:[.,]\d{1,2})?)\s*(?:manat|azn|₼)")
    if budget and (has("budce|maksimum|en coxu") or not has("balans|pulqabi|wallet|neceye|qiymet|yukle")):
        st["budget"] = int(Decimal(budget[1].replace(",","."))*100)
    if has("budce.*(yoxdur|limitsiz)|mehdudiyyet yoxdur"):
        st.pop("budget",None)
    if days or has("hefte|ayliq"):
        st["days"] = int(days[1]) if days else (7 if has("hefte") else 28)
    if gb:
        st["gb"] = float(gb[1].replace(",","."))
        st["minimum"] = bool(has("en azi|minimum|az olma"))
        if st["minimum"]:
            st["min_gb"] = st["gb"]
        elif not has(r"^bes\b") or st["gb"] < st.get("min_gb",0):
            st.pop("min_gb",None)
    if has("350 ?mb|1[.,]5 ?gb"):
        return cite("NET-12" if has("350") else ("NET-06" if has("ayliq|28") else "NET-13"),"HP-02")
    buy = bool(has(BUY) and not has(PRICE) and not has(NO))
    if not (gb or days or budget or buy or has("internet|paket|hefte|ayliq|teklif|kicik")):
        return lookup(text, st)
    size, duration = st.get("gb"),st.get("days")
    if duration==7 and not gb and has("hefte|7 ?gun"):
        st["gb"] = size = 2
    if not size and duration==7:
        size = 2
    if not size:
        return answer("Neçə GB və neçə gün üçün internet istəyirsiniz? Büdcəniz nə qədərdir?" if not duration else "Neçə GB internet lazımdır?")
    if st.get("minimum"):
        size = next((v for v in CATALOG if v>=size and (not duration or (7 if v==2 else 28)==duration)),size)
    pid = CATALOG.get(size)
    if not pid:
        return answer("Bu həcm üçün dəqiq seçim tapa bilmədim. Burada 2, 3 və 6 GB paketlərini aktivləşdirə bilərəm.","HP-02")
    if pid not in PACKS:
        return cite(pid,"HP-02")
    vol, period, price = PACKS[pid]
    if duration and duration!=period:
        return answer(f"{vol} GB əlavə paketin müddəti {period} gündür. {duration} gün üçün başqa həcm uyğun olar?",pid)
    if has("pulqabi|wallet|cuzdan") and not buy:
        checked=quote(a,st,pid,rid,False)
        if "almaq mümkündür" in checked["reply"]:
            first=min(price,a["mobile_q"])
            return answer(f"{vol} GB paketi {period} gün üçün {money(price)}-dir və avtomatik yenilənir. "
                          f"Mobil balansdan {money(first)}, pulqabından yalnız razılığınızla {money(price-first)} ödənə bilər. "
                          "Tarif dəyişmir. Hələ ödəniş edilməyib.",pid,"GEN-01","HP-05")
        return checked
    if buy or has("kece biler|ala biler|mumkun|kicik|catir|bes edir"):
        return quote(a,st,pid,rid,buy)
    if "budget" in st:
        advice = budget_advice(a,st,pid)
        if advice:
            return advice
    if vol==3 and has("tarif|muqayise|en ucuz"):
        return answer("28 gün üçün ən ucuz uyğun əlavə 3 GB paketi 9 AZN-dir, avtomatik yenilənir və tarifinizi dəyişmir. DigiMax 3 GB isə 14 günlük, 8 AZN-lik əsas tarifdir.","NET-01","GEN-01","DM-03")
    return answer(f"{vol} GB əlavə paket {period} gün üçün {money(price)}-dir. Avtomatik yenilənir.",pid)
