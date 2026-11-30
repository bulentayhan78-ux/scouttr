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

# ---------------------------------------------------------------- ÜST ONLY
# Kullanici karari: ALT bahis onerilmez. Yalnizca UST yonlu secimler.
# "KG Yok" ve "Alt" iceren tum etiketler elenir.
def _bariz_mi(label):
    """1.5 Üst gibi çok yüksek olasılıklı 'ucuz' hatlar banko için uygun değil."""
    return label in ("1.5 Üst", "0.5 Üst")


def _ust_mu(label):
    """Etiket bir UST (over) secimi mi?"""
    if "Alt" in label:
        return False
    if "Yok" in label:
        return False
    if "Üst" in label:
        return True
    if "KG Var" in label:
        return True
    if label in ("Ev Sahibi Kazanır (1)", "Deplasman Kazanır (2)"):
        return True          # 1X2 tarafi — alt/ust degil, serbest
    return False


def _p(m):
    """Market model olasılığı (0-1)."""
    return (m.get("model") or 0) / 100.0


def _edge(m):
    e = m.get("edge")
    return (e or 0) / 100.0


def _adaylar(a, tur="mac", ust_only=True):
    """Bir maçın banko adaylarını çıkarır. tur: 'mac' | 'korner' | 'gol' | 'kart'"""
    out = []
    for m in a.get("markets") or []:
        lbl = m.get("label", "")
        korner = "Korner" in lbl
        if tur == "korner" and not korner:
            continue
        if tur == "mac" and korner:
            continue
        if tur == "gol" and not (korner == False and ("Üst" in lbl or "KG" in lbl or "Kazanır" in lbl)):
            continue
        if tur == "kart":
            continue          # kart markets yok — ayri hesap
        # --- ALT BAHIS YASAK ---
        if ust_only and not _ust_mu(lbl):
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


def _tum_adaylar(analyses, tur="mac", ust_only=True):
    out = []
    for a in analyses or []:
        out.extend(_adaylar(a, tur=tur, ust_only=ust_only))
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

# ================================================================ ÜST ONLY SETLER
def en_guvenilir(analyses, n=3):
    """
    Yukarıdaki "En Güvenilir" butonu — tüm marketlerden en yüksek
    kalibre olasılıklı n maç. Sadece ÜST yönlü.
    """
    aday = _tum_adaylar(analyses, tur="mac", ust_only=True)
    aday.sort(key=lambda x: -x["puan"])
    essiz = _essiz(aday, n)
    return dict(liste=essiz, not_="Yalnızca üst yönlü seçimler. Her maçtan tek seçim.")


def gol_analizi(analyses, n=3):
    """
    ⚽ GOL butonu — yalnızca GOL ÜST hatları (2.5 Üst / 3.5 Üst / KG Var).
    Alt bahis yok; sadece üst.
    """
    # Kullanici istegi: 1.5 / 2.5 / 3.5 ve KG Var
    GOL_ETIKET = {"1.5 Üst", "2.5 Üst", "3.5 Üst", "KG Var"}
    aday = []
    for a in analyses or []:
        for m in a.get("markets") or []:
            lbl = m.get("label", "")
            if lbl not in GOL_ETIKET:
                continue
            p = (m.get("model") or 0) / 100.0
            if p < 0.45 or p > 0.97:
                continue
            e = (m.get("edge") or 0) / 100.0
            aday.append(dict(
                mac=f"{a['home']} - {a['away']}",
                lig=a.get("league", ""), div=a.get("div", ""),
                saat=a.get("time", ""), tarih=a.get("date", ""),
                secim=lbl, olasilik=round(p * 100, 1),
                oran=m.get("fair"), market_oran=m.get("odds"),
                edge=(round(e * 100, 1) if m.get("edge") is not None else None),
                puan=round((p - 0.45 * max(0.0, -e) - (0.09 if _bariz_mi(lbl) else 0)) * 100, 2),
                mac_id=a.get("home", "") + "|" + a.get("away", ""),
                beklenen_gol=a.get("lambdas"),
                bariz=_bariz_mi(lbl),
            ))
    aday.sort(key=lambda x: -x["puan"])
    liste = _essiz(aday, n)
    # her hat icin en iyi mac (1.5 / 2.5 / 3.5 / KG Var)
    hatlar = {}
    for x in aday:
        lbl = x["secim"]
        if lbl not in hatlar or x["puan"] > hatlar[lbl]["puan"]:
            hatlar[lbl] = x
    sira = ["1.5 Üst", "2.5 Üst", "3.5 Üst", "KG Var"]
    hat_listesi = [hatlar[k] for k in sira if k in hatlar]
    return dict(liste=liste, hatlar=hat_listesi,
                not_="Yalnızca gol ÜST hatları: 1.5 / 2.5 / 3.5 Üst ve KG Var. Alt yok.")


def korner_analizi(analyses, n=3, esik=58.0):
    """🚩 KORNER butonu — v2 motoru.

    v2 farklari:
      * 11.5 hatti dahil (8.5 / 9.5 / 10.5 / 11.5)
      * olasilik = ampirik son-10 (%60) + Poisson (%40); sakatlik carpanli
      * guven skoru: tutarlilik + orneklem + H2H
      * esik altindakiler 'GEC' olarak isaretlenir, listeye girmez
    """
    aday, gecen = [], []
    for a in analyses or []:
        c = a.get("corners") or {}
        v2 = c.get("v2")
        if not v2:
            continue
        karar = v2.get("karar") or {}
        guven = v2.get("guven") or 0
        hatlar = v2.get("hatlar") or {}
        cizgi = karar.get("cizgi")
        olas = karar.get("olasilik")

        kayit = dict(
            mac="%s - %s" % (a.get("home", ""), a.get("away", "")),
            lig=a.get("league", ""), div=a.get("div", ""),
            saat=a.get("time", ""), tarih=a.get("date", ""),
            mac_id="%s|%s" % (a.get("home", ""), a.get("away", "")),
            guven=guven,
            hatlar=hatlar,
            aralik=v2.get("aralik"),
            lam=v2.get("lam"),
            h2h=v2.get("h2h"),
            sakat_carpan=v2.get("sakat_carpan"),
            lin=v2.get("lin"),
        )

        if not cizgi or olas is None:
            kayit.update(secim=None, olasilik=round(hatlar.get("8.5", 0), 1),
                         gec=True, sebep="8.5 üstü için yeterli güven yok")
            gecen.append(kayit)
            continue
        if olas < esik and guven < 55:
            kayit.update(secim=None, olasilik=olas, gec=True,
                         sebep="olasılık %%%.1f, güven %%%.1f — eşik altı" % (olas, guven))
            gecen.append(kayit)
            continue

        kayit.update(
            secim="%s Korner Üst" % cizgi,
            olasilik=olas,
            oran=round(100.0 / olas, 2) if olas else None,
            market_oran=None, edge=None,
            puan=round(olas * 0.55 + guven * 0.45, 2),
            gec=False,
            bariz=False,
        )
        aday.append(kayit)

    aday.sort(key=lambda x: -x["puan"])
    return dict(liste=_essiz(aday, n),
                gecen=sorted(gecen, key=lambda x: -x["olasilik"]),
                not_="Yalnızca korner ÜST. 8.5 / 9.5 / 10.5 / 11.5. "
                     "Eşiği geçemeyenler 'GEÇ' olarak ayrıldı. Alt yok.")


def korner_bankosu(analyses, esik=62.0):
    """Günün korner bankosu — v2 motoru, en yuksek puanli tek secim."""
    r = korner_analizi(analyses, n=1, esik=esik)
    liste = r.get("liste") or []
    if not liste:
        return dict(birinci=None, yedek=[], gecen=r.get("gecen", [])[:5],
                    sebep="Bugün korner için yeterli güvende maç yok.")
    return dict(birinci=liste[0], yedek=r.get("gecen", [])[:3],
                gecen=r.get("gecen", [])[:5])




def kart_analizi(analyses, n=3):
    """
    🟨 SARI KART butonu — kart ÜST hatları.
    engine kart markets listesine 3.5/4.5 hatları olarak ekleniyor;
    burada 'kart' alanindan dogrudan hesapliyoruz.
    """
    aday = []
    for a in analyses or []:
        kart = a.get("cards") or {}
        lines = kart.get("lines") or {}
        exp = kart.get("expected")
        if not lines:
            continue
        for ln, v in lines.items():
            over = (v or {}).get("over")
            if over is None:
                continue
            p = over / 100.0
            if p < 0.45 or p > 0.95:
                continue
            aday.append(dict(
                mac=f"{a['home']} - {a['away']}",
                lig=a.get("league", ""), div=a.get("div", ""),
                saat=a.get("time", ""), tarih=a.get("date", ""),
                secim=f"{ln} Kart Üst",
                olasilik=round(p * 100, 1),
                oran=round(1 / p, 2) if p > 0.02 else None,
                market_oran=None, edge=None,
                puan=round(p * 100, 2),
                mac_id=a.get("home", "") + "|" + a.get("away", ""),
                beklenen_kart=exp,
            ))
    aday.sort(key=lambda x: -x["puan"])
    return dict(liste=_essiz(aday, n),
                not_="Yalnızca sarı kart ÜST hatları. Kart sayısı hakeme çok bağlıdır.")


def hizli_paket(analyses, n=3):
    """Dört butonun tamamı — /api/hizli için."""
    return dict(
        guvenilir=en_guvenilir(analyses, n),
        gol=gol_analizi(analyses, n),
        korner=korner_analizi(analyses, n),
        kart=kart_analizi(analyses, n),
        mac_sayisi=len(analyses or []),
    )
