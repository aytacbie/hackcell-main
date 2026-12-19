"""Budget planner: the best tariff and pack for a monthly limit. Plain arithmetic, no model.

Every period in the base (1, 7, 14, 28 days) divides 28, so plans are compared over 28 days exactly.
A year holds 13 such periods, not 12: the real monthly cost is 13/12 of the 28-day price.
"""
from knowledge import KB

# id: (MB, minutes, days, price in qəpik, code to dial). test_budget.py checks each row against the base.
TARIFFS = {"DM-01": (300, 30, 1, 100, "*750*4*200#"), "DM-02": (1000, 100, 7, 400, "*750*4*201#"),
           "DM-03": (3000, 200, 14, 800, "*750*4*203#"), "DM-04": (5000, 300, 28, 1200, "*750*4*205#"),
           "DM-05": (10000, 600, 28, 1800, "*750*4*210#"), "DM-06": (25000, 1500, 28, 3000, "*750*4*225#"),
           "PP-01": (60000, 3000, 28, 6000, "*750*4*160#"), "PP-02": (100000, 5000, 28, 9000, "*750*4*1100#")}
EXTRAS = {"NET-09": (2000, 7, 400, "*100*2000#"), "NET-01": (3000, 28, 900, "*100*3#"), "NET-02": (6000, 28, 1200, "*100*6#"),
          "NET-03": (12000, 28, 1900, "*100*12#"), "NET-04": (30000, 28, 2900, "*100*30#"), "NET-05": (56000, 28, 3900, "*100*56#")}
BUYABLE = {"NET-09", "NET-01", "NET-02"}


def build(tariff, extra, current):
    mb, minutes, days, price, code = TARIFFS[tariff]
    times = 28 // days
    parts = [{"id": tariff, "name": KB[tariff]["title"], "days": days, "price_q": price, "code": None if tariff == current else code}]
    total_mb, cost = mb * times, price * times
    if extra:
        mb2, days2, price2, code2 = EXTRAS[extra]
        times2 = 28 // days2
        parts.append({"id": extra, "name": KB[extra]["title"], "days": days2, "price_q": price2, "code": code2, "buyable": extra in BUYABLE})
        total_mb += mb2 * times2
        cost += price2 * times2
    change = tariff != current
    return {"parts": parts, "gb": total_mb / 1000, "minutes": minutes * times, "cost_q": cost, "year_q": cost * 13,
            "month_q": round(cost * 13 / 12), "change": change, "short_period": min(p["days"] for p in parts) < 28,
            "source_ids": [p["id"] for p in parts] + (["GEN-01"] if extra else []) + (["TAR-02"] if change else [])}


def plan(budget_q, gb, minutes, current=None):
    """Cheapest, largest and no-tariff-change plans, or what is missing when nothing fits."""
    every = [build(t, e, current) for t in TARIFFS for e in (None, *EXTRAS)]
    simple = lambda p: (p["cost_q"], len(p["parts"]), p["short_period"], p["change"], -p["gb"])
    enough = sorted((p for p in every if p["gb"] >= gb and p["minutes"] >= minutes), key=simple)
    fits = [p for p in enough if p["month_q"] <= budget_q]
    own = [p for p in enough if not p["change"]]
    now = build(current, None, current) if current in TARIFFS else None
    reachable = [p for p in every if p["month_q"] <= budget_q and p["minutes"] >= minutes]
    best = fits[0] if fits else None
    return {"fits": bool(fits), "cheapest": best,
            "largest": min(fits, key=lambda p: (-p["gb"], *simple(p))) if fits else None,
            "keep": own[0] if own and own[0]["month_q"] <= budget_q else None,
            "keep_needs_q": own[0]["month_q"] if own else None,
            "needs_q": enough[0]["month_q"] if enough else None,
            "closest": min(reachable, key=lambda p: (-p["gb"], *simple(p))) if reachable and not fits else None,
            "now": now, "saving_year_q": max(0, now["year_q"] - best["year_q"]) if now and best else 0}
