"""
banko.py — ScoutTR günün bankosu + kupon + korner bankosu
========================================================
Girdi: engine.scan() çıktısı (analiz listesi)
Çıktı: üç seçki — hepsi OLASILIK dilinde, kesinlik iddiası yok.

  gunun_bankosu()  → tek maç, en yüksek kalibre olasılıklı seçim
  gunun_kuponu()   → 2 maçlık kombin, birleşik olasılık
  korner_bankosu() → en güvenilir korner hattı

Banko ≠ kesin. "Banko" burada "günün en yüksek olasılıklı seçimi" demek.
"""

# Bariz/ucuz hatlar — "banko" diye sunulmaya değmez
TRIVIAL = {
    "1.5 Üst", "0.5 Üst",
    "8.5 Korner Alt", "9.5 Korner Alt", "10.5 Korner Alt", "11.5 Korner Alt",
}


def _p(m):
    """Market model olasılığı (0-1)."""
    return (m.get("model") or 0) / 100.0


def _edge(m):
    e = m.get("edge")
    return (e or 0) / 100.0


def _adaylar(a, tur="mac"):
    """Bir maçın banko adaylarını çıkarır. tur: 'mac' | 'korner'"""
    out = []
    for m in a.get("markets") or []:
        lbl = m.get("label", "")
        korner = "Korner" in lbl
        if tur == "korner" and not korner:
            continue
        if tur == "mac" and korner:
            continue
        if lbl in TRIVIAL:
            continue
        p = _p(m)
        if p < 0.50 or p > 0.94:      # çok düşük veya bariz-yüksek → banko değil
            continue
        # banko puanı: olasılık, negatif edge cezalı
        puan = p - 0.45 * max(0.0, -_edge(m))
        out.append(dict(
            mac=f"{a['home']} - {a['away']}",
            lig=a.get("league", ""), div=a.get("div", ""),
            saat=a.get("time", ""), tarih=a.get("date", ""),
            secim=lbl,
            olasilik=round(p * 100, 1),
            oran=m.get("fair"),
            market_oran=m.get("odds"),
            edge=(round(_edge(m) * 100, 1) if m.get("edge") is not None else None),
            korner=korner,
            puan=round(puan * 100, 2),
            mac_skor=a.get("score"),
            mac_id=a.get("home", "") + "|" + a.get("away", ""),
        ))
    return out


def _tum_adaylar(analyses, tur="mac"):
    out = []
    for a in analyses or []:
        out.extend(_adaylar(a, tur=tur))
    return out


def _essiz(aday, n):
    """Aynı maçtan birden fazla seçim almayacak şekilde n adet döndürür."""
    out, gorulen = [], set()
    for x in aday:
        if x["mac_id"] in gorulen:
            continue
        out.append(x)
        gorulen.add(x["mac_id"])
        if len(out) >= n:
            break
    out.sort(key=lambda x: -x["puan"])
    return out


def gunun_bankosu(analyses, n=3):
    """
    Günün banko maçı — en yüksek kalibre olasılıklı seçim.
    Yanında 2 yedek aday da döner (ilk tercih tutmazsa).
    """
    aday = _tum_adaylar(analyses, tur="mac")
    aday.sort(key=lambda x: -x["puan"])
    if not aday:
        return None
    essiz = _essiz(aday, n)
    return dict(birinci=essiz[0], yedekler=essiz[1:], toplam_aday=len(aday))


def gunun_kuponu(analyses):
    """
    2 maçlık banko kupon — iki ayrı maçtan en yüksek olasılıklı seçimler.
    Birleşik olasılık = p1 × p2 (bağımsız varsayım).
    """
    aday = _tum_adaylar(analyses, tur="mac")
    aday.sort(key=lambda x: -x["puan"])
    secili = _essiz(aday, 2)
    if len(secili) < 2:
        return None
    p1, p2 = secili[0]["olasilik"] / 100.0, secili[1]["olasilik"] / 100.0
    birlesik = p1 * p2
    return dict(
        ayaklar=secili,
        birlesik_olasilik=round(birlesik * 100, 1),
        birlesik_oran=round(1 / birlesik, 2) if birlesik > 0.02 else None,
        adil_getiri=round(1 / birlesik, 2) if birlesik > 0.02 else None,
    )


def korner_bankosu(analyses, n=3):
    """
    Günün korner bankosu — en güvenilir korner hattı.
    Korner tahminleri gollerden daha gürültülü; bu yüzden ayrı ve
    daha muhafazakâr eşik (olasılık ≥ %58).
    """
    aday = _tum_adaylar(analyses, tur="korner")
    aday.sort(key=lambda x: -x["puan"])
    guvenli = [x for x in aday if x["olasilik"] >= 58.0]
    if not guvenli:
        guvenli = aday[:1]
    essiz = _essiz(guvenli, n)
    return dict(birinci=(essiz[0] if essiz else None),
                yedekler=essiz[1:],
                toplam_aday=len(aday),
                not_="Korner tahminleri gol tahminlerinden daha gürültülüdür. "
                      "Ayrı ve daha küçük birimle değerlendir.")


def gunluk_paket(analyses):
    """Üçünü birlikte döndürür — /api/banko için."""
    b = gunun_bankosu(analyses)
    k = gunun_kuponu(analyses)
    ko = korner_bankosu(analyses)
    return dict(banko=b, kupon=k, korner=ko,
                mac_sayisi=len(analyses or []))


if __name__ == "__main__":
    import json
    import engine
    res, tot = engine.scan(top=999)
    print(f"analiz: {len(res)} maç\n")
    pk = gunluk_paket(res)

    b = pk["banko"]["birinci"]
    print("BANKO MAÇ :", b["mac"], "|", b["lig"])
    print("   seçim  :", b["secim"], f"%{b['olasilik']}")
    print("   fair   :", b["oran"], " edge:", b["edge"])
    for y in pk["banko"]["yedekler"]:
        print("   yedek :", y["mac"], "|", y["secim"], f"%{y['olasilik']}")

    print("\nKUPON (2 maçlık):")
    for ay in pk["kupon"]["ayaklar"]:
        print(f"   {ay['mac']:42s} {ay['secim']:22s} %{ay['olasilik']}")
    print(f"   birleşik: %{pk['kupon']['birlesik_olasilik']}  adil oran {pk['kupon']['birlesik_oran']}")

    kb = pk["korner"]["birinci"]
    print("\nKORNER BANKO:", kb["mac"], "|", kb["secim"], f"%{kb['olasilik']}")
    for y in pk["korner"]["yedekler"]:
        print("   yedek :", y["mac"], "|", y["secim"], f"%{y['olasilik']}")
