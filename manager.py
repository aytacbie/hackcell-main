"""State transitions and numeric slot updates shared by local and model routes."""
import re
from enum import Enum
from decimal import Decimal
from knowledge import norm, answer, cite
from payment import budget_advice, PACKS, money, confirm, reconcile
from dialogue import respond as route, BUY, PRICE, YES, DENY, NO, UNSAFE


class Phase(str,Enum):
    IDLE="idle"
    ASK="clarification"
    OFFER="recommendation"
    WAIT="awaiting_confirmation"
    CHECK="recovery"
    DONE="completed"
    CANCEL="cancelled"


def transition(st, phase, result):
    st["phase"] = phase.value
    st["last_sources"] = result["source_ids"]
    return result


def finish(st,result):
    if "uncertain" in st:
        phase = Phase.CHECK
    else:
        phase = Phase.DONE if not result["source_ids"] else Phase.CANCEL
        for k in ("gb","days","minimum","min_gb","alternative","budget","wallet","buy_pending","selected","waiting"):
            st.pop(k,None)
    return transition(st,phase,result)


def handle(message,rid,st,a,call,checkpoint):
    text = " ".join(norm(message).split())
    def has(pattern):
        return re.search(pattern,text)
    phase = st.get("phase","idle")
    if "uncertain" in st:
        return finish(st,reconcile(st,a))
    alternative = st.pop("alternative",None)
    if alternative and phase==Phase.OFFER and re.fullmatch(
            r"(?:beli|he|goster|beli,? goster|alternativi goster|bolgunu goster|onu al|al|aktiv et|qos)[.!]*",text):
        # This is agreement to see a quote, never payment authorization.
        text = f"{PACKS[alternative][0]} gb al"
    suggestion = st.pop("suggestion",None)
    if suggestion and text.strip(".! ")=="teklif goster":
        for key,value in suggestion.items():
            st.setdefault(key,value)
        text="paket al"
    old = st.get("quote")
    if old and phase==Phase.WAIT and YES.fullmatch(text) and text.strip(".! "):
        st.pop("quote")
        st["phase"] = Phase.CHECK.value
        return finish(st,confirm(old,a,st,call,checkpoint))
    if has(UNSAFE) or has(DENY) and old:
        result = route(message,rid,st,a,call,checkpoint)
        st.pop("buy_pending",None)
        return transition(st,Phase.CANCEL,result)
    if YES.fullmatch(text) and not has(BUY):
        st.pop("quote",None)
        return transition(st,Phase.IDLE,answer("Qüvvədə olan təklif yoxdur. Alış üçün paketi seçin."))
    st.pop("quote",None)
    if has(r"\d{10,}"):
        return transition(st,Phase.IDLE,answer("Kart və təsdiq kodlarını paylaşmayın. Xidmətin adını yazın.","HP-08"))
    if has(r"^(salam|salam hackcell|salam necesen)[!?. ]*$"):
        return transition(st,Phase.IDLE,answer("Salam! Paket seçmək, balansı yoxlamaq və ya xidmət problemini həll etmək istəyirsiniz?"))
    if has(r"^(yox|xeyr|imtina edirem|legv et|alma|dayan|fikrimi deyisdim)[!. ]*$"):
        st.pop("buy_pending",None)
        return transition(st,Phase.CANCEL,answer("Alış dayandırıldı. Ödəniş edilmədi.","HP-06"))
    if has(r"^(yeniden basla|sifirla|yeni sohbet)[!. ]*$"):
        account=st["account"]
        st.clear()
        st["account"]=account
        return transition(st,Phase.IDLE,answer("Əvvəlki seçimlər silindi. Nə axtarırsınız?"))

    if has(r"^(alinmadi|yene de alinmadi|hele de islemir|problem qalir|duzelmedi)") and st.get("topic")=="roam":
        return transition(st,Phase.IDLE,answer(
            "SIM kartı başqa telefonda yoxlayın. Problem qalırsa, onlayn dəstəkdə “Operator” yazın. "
            "Göndərmək üçün xülasə — Xaricdə şəbəkəyə qoşula bilmirəm, ilkin addımlar kömək etmədi.",
            "ROAM-03","SUP-01"))
    if has(r"balansimi (yoxla|goster)|ne qeder pulum var|nece manatim var") and not has("paket|gb"):
        from payment import balances
        return transition(st,Phase.IDLE,answer(balances(a)))
    if has(r"tarif.*(deyissem|deyisende|kecsem)") and has("qal|bonus|it|sil"):
        return transition(st,Phase.IDLE,cite("TAR-02","TAR-03"))
    if has("yukle|odenis kart") and has(r"\d+\s*(manat|azn)") and has("gun|aktiv|muddet"):
        amount = int(has(r"(\d+)(?:[,.]\d+)?\s*(?:manat|azn)")[1])
        return transition(st,Phase.IDLE,cite("PAY-02" if amount>=20 else "PAY-01","LINE-01"))
    if has("digimax|tarif") and has(r"3\s*gb") and has("ferq|muqayise|yoxsa"):
        return transition(st,Phase.IDLE,cite("DM-03","NET-01","GEN-01"))
    if has(r"3\s*gb.*6\s*gb|6\s*gb.*3\s*gb") and has("ferq|muqayise|yoxsa|hansi"):
        return transition(st,Phase.OFFER,answer(
            "Hər ikisi 28 günlükdür və avtomatik yenilənir. 3 GB 9 AZN, 6 GB 12 AZN-dir. "
            "Əlavə 3 AZN ödəməklə ikiqat həcm alırsınız. Tarifiniz dəyişmir.","NET-01","NET-02","GEN-01"))

    # Resolve short replies against the preceding question, preserving other slots.
    text = re.sub(r"\b(iki|uc|alti|doqquz|on iki|on)\s+(gb|qb|giga|manat|azn)",
                  lambda m:dict(iki="2",uc="3",alti="6",doqquz="9",on="10",**{"on iki":"12"})[m[1]]+" "+m[2],text)
    if phase in (Phase.ASK,Phase.OFFER,Phase.WAIT):
        bare = re.fullmatch(r"(?:bes |en azi |minimum |hec olmasa )?(\d{1,3})(?: olsun)?[?.!]*",text)
        if bare:
            unit = st.get("waiting","gb")
            text = text.rstrip("?.!")+" "+unit
        if has(r"^(\d+)(?: gb)? (?:yox|deyil),? \d+"):
            text = re.sub(r"^\d+(?: gb)? (?:yox|deyil),? ","",text)
            if not has("gb|manat|gun"):
                text += " gb"
        if old and has(r"\d+\s*(?:gb|qb)") and has("olsun|evezine|deyis") and not has(PRICE):
            text += " al"
    if has(r"hec olmasa"):
        text=text.replace("hec olmasa","en azi")
    if has(r"^(qiymeti|neceye|bes qiymeti|ne qederdir)") and st.get("gb"):
        text += " paket"
    if has(r"budce.*(qaldir|artir|endir|azalt)") and has(r"\d+"):
        text = re.sub(r"(\d+)(?:[- ]?(?:e|a))? (qaldir|artir|endir|azalt)",r"\1 manat \2",text)
    if has(r"en cox internet|maksimum internet|en boyuk paket|en serfeli|ne ala biler|ne al[aı]m|ne meslehet"):
        cap = has(r"(\d+(?:[.,]\d+)?)\s*(manat|azn|₼)")
        if cap:
            st["budget"]=int(Decimal(cap[1].replace(",","."))*100)
        period=has(r"(\d+)\s*gun")
        if period:
            st["days"]=int(period[1])
        if "budget" in st and not has(r"\d+\s*gb"):
            options=[(v,d,p,k) for k,(v,d,p) in PACKS.items()
                     if d==st.get("days",d) and p<=st["budget"] and v>=st.get("gb",0)]
            if options:
                v,d,p,k=max(options)
                st["selected"]=v
                st["gb"]=v
                advice=budget_advice(a,st,k)
                if advice:
                    return transition(st,Phase.OFFER,advice)
                return transition(st,Phase.OFFER,answer(
                    f"Burada aktivləşdirilə bilən uyğun paketlər arasında ən böyük həcm {v} GB-dır. "
                    f"{d} gün üçün {money(p)}. Avtomatik yenilənir. Büdcənizdən {money(st['budget']-p)} qalır.",k,"HP-02"))
            return transition(st,Phase.ASK,answer("Bu şərtlərlə aktivləşdirə biləcəyim paket yoxdur. Büdcəni və ya müddəti dəyişək?","HP-02","NET-01","NET-02","NET-09"))
    if phase==Phase.OFFER and st.get("selected") and has(BUY) and not has(r"\d") and not has(NO):
        text += f" {st['selected']} gb"
    st.pop("selected",None)
    if phase==Phase.ASK and st.pop("buy_pending",False) and has(r"\d+\s*(gb|qb|gun)") and not has(PRICE) and not has(NO):
        text += " al"
    if has(r"^(?:bes )?\d+\s*(?:gb|qb).*(?:yox|deyil),?\s*\d+\s*(?:gb|qb)"):
        text=re.split(r"(?:yox|deyil),?\s*",text)[-1]
    result = route(text,rid,st,a,call,checkpoint)
    ids=result["source_ids"]
    if "suggestion" in st:
        return transition(st,Phase.ASK,result)
    if "quote" in st:
        return transition(st,Phase.WAIT,result)
    if not ids and "Neçə GB" in result["reply"]:
        st["waiting"]="gb"
        st["buy_pending"]=bool(has(BUY) and not has(NO))
        return transition(st,Phase.ASK,result)
    st.pop("waiting",None)
    st.pop("buy_pending",None)
    if ids and ids[0] in PACKS and st.get("gb"):
        st["selected"]=PACKS[ids[0]][0]
        return transition(st,Phase.OFFER,result)
    return transition(st,Phase.IDLE,result)
