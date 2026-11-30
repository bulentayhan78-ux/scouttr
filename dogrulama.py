"""
ScoutTR · DOĞRULAMA MOTORU
--------------------------
Dünkü maçlarda modelin ne dediğini, maç öncesi veriyle yeniden hesaplayıp
gerçek sonuçla karşılaştırır.

ÖNEMLİ (sızıntı önleme):
  · Takım istatistikleri, maçın OYNANDIĞI GÜNDEN ÖNCEKİ maçlardan hesaplanır.
  · Önceki sezon (2526) tümüyle kullanılır; güncel sezon sadece maçtan önceki kısmı.
  · Böylece model "geleceği görmüş" olmaz.
"""

import io, csv, os, time, json, unicodedata
from collections import defaultdict

import engine

# Dogrulama sirasinda sakatlik API'sine gidilmez: hem yavas hem de
# "o gunku" kadro bilgisi artik yok. Model yalnizca mac oncesi istatistikle calisir.
engine.squads = None

DIV_NAME = engine.DIVS


# ------------------------------------------------------------------ yardımcı
def _akey(div, home, away):
    return (div, engine.norm(home), engine.norm(away))


def _csv_yolu(div, season):
    return os.path.join(engine.CACHE, f"{div}_{season}.csv")


def _oku(div, season):
    yol = _csv_yolu(div, season)
    if not os.path.exists(yol):
        return []
    try:
        with open(yol, encoding="utf-8-sig", errors="ignore") as f:
            return list(csv.DictReader(f))
    except Exception:
        return []


def gecmis_haritasi():
    """(div, home_norm, away_norm) -> gerçek sonuç satırı."""
    harita = {}
    for div in DIV_NAME:
        if div in engine.SPORTOTO_DIVS:
            continue
        for sz in ("2627", "2526"):
            for r in _oku(div, sz):
                h = (r.get("HomeTeam") or "").strip()
                a = (r.get("AwayTeam") or "").strip()
                if not h or not a:
                    continue
                harita.setdefault(_akey(div, h, a), r)
    return harita


# ------------------------------------------------------------------ veri (maç öncesi)
def veri_kes(hedef_tarih):
    """
    Sadece hedef_tarihten ÖNCE oynanmış maçlarla veri kur.
    analyze_fixture'ın beklediği sözlüğü üretir.
    """
    hedef = engine._tarih_key(hedef_tarih)
    games_by_div = defaultdict(list)
    for div in DIV_NAME:
        if div in engine.SPORTOTO_DIVS:
            continue
        oyunlar = []
        onceki = engine.load_results(div, "2526", 0.35)
        guncel = engine.load_results(div, "2627", 1.0)
        for g in onceki + guncel:
            if engine._tarih_key(g["date"]) < hedef:
                oyunlar.append(g)
        games_by_div[div] = oyunlar

    base_by_div = {}
    ref_cards = defaultdict(lambda: [0.0, 0.0])
    for div, gs in games_by_div.items():
        b = engine.league_baseline(gs) if gs else None
        if b:
            base_by_div[div] = b
        for g in gs:
            if g["ref"] and g["hy"] is not None and g["ay"] is not None:
                rec = ref_cards[engine.norm(g["ref"])]
                rec[0] += (g["hy"] + g["ay"] + 2 * (g["hr"] or 0) + 2 * (g["ar"] or 0)) * g["w"]
                rec[1] += g["w"]
    ref_stats = {k: dict(matches=int(v[1]), avg_cards=round(v[0] / v[1], 2))
                 for k, v in ref_cards.items() if v[1] >= 3}
    return dict(games_by_div=games_by_div, base_by_div=base_by_div, ref_stats=ref_stats)


# ------------------------------------------------------------------ tahmin
def _tahmin(a):
    """analiz çıktısından (etiket, olasılık) listesi çıkar."""
    P = a["probs"]
    F = a["first_half"]
    C = a["corners"]["lines"]
    K = a["cards"]["lines"]
    v2 = (a["corners"].get("v2") or {})
    tahmin = [
        ("MS 1", P["p1"]), ("MS X", P["px"]), ("MS 2", P["p2"]),
        ("1.5 Üst", P["over15"]), ("2.5 Üst", P["over25"]), ("3.5 Üst", P["over35"]),
        ("KG Var", P["btts"]),
        ("İY 0.5 Üst", F["over05"]),
        ("8.5 Korner Üst", C.get("8.5", {}).get("over")),
        ("9.5 Korner Üst", C.get("9.5", {}).get("over")),
        ("10.5 Korner Üst", C.get("10.5", {}).get("over")),
        ("3.5 Kart Üst", K.get("3.5", {}).get("over")),
        ("4.5 Kart Üst", K.get("4.5", {}).get("over")),
    ]
    # korner v2 kararı (çizgi + olasılık)
    karar = (v2.get("karar") or {})
    if karar.get("cizgi"):
        tahmin.append((f"{karar['cizgi']} Korner Üst (v2)", karar.get("olasilik")))
    return [(l, p) for l, p in tahmin if p is not None and l]


def _gerceklesen(g):
    """Gerçek maç satırından (etiket -> True/False) sözlüğü."""
    hg, ag = int(g["FTHG"]), int(g["FTAG"])
    hthg, htag = g.get("HTHG"), g.get("HTAG")
    hc, ac = g.get("HC"), g.get("AC")
    hy, ay = g.get("HY"), g.get("AY")
    hr, ar = g.get("HR"), g.get("AR")
    toplam = hg + ag
    out = {
        "MS 1": hg > ag, "MS X": hg == ag, "MS 2": hg < ag,
        "1.5 Üst": toplam > 1.5, "2.5 Üst": toplam > 2.5, "3.5 Üst": toplam > 3.5,
        "KG Var": hg > 0 and ag > 0,
    }
    if hthg not in (None, "") and htag not in (None, ""):
        out["İY 0.5 Üst"] = (int(hthg) + int(htag)) > 0.5
    if hc not in (None, "") and ac not in (None, ""):
        tc = int(hc) + int(ac)
        out["8.5 Korner Üst"] = tc > 8.5
        out["9.5 Korner Üst"] = tc > 9.5
        out["10.5 Korner Üst"] = tc > 10.5
        out["11.5 Korner Üst"] = tc > 11.5
        out["toplam_korner"] = tc
    if hy not in (None, "") and ay not in (None, ""):
        tk = int(hy) + int(ay) + int(hr or 0) + int(ar or 0)
        out["3.5 Kart Üst"] = tk > 3.5
        out["4.5 Kart Üst"] = tk > 4.5
        out["toplam_kart"] = tk
    out["skor"] = f"{hg}-{ag}"
    if hthg not in (None, "") and htag not in (None, ""):
        out["ilk_yari"] = f"{hthg}-{htag}"
    return out


def _sev(prob):
    if prob is None:
        return "Yok"
    if prob >= 70:
        return "Güçlü"
    if prob >= 58:
        return "Makul"
    if prob >= 45:
        return "Zayıf"
    return "Yok"          # <45 zaten tersini söylüyor: "tahmin" sayılmaz


def mac_dogrula(div, home, away, g, data):
    fx = dict(div=div, league=DIV_NAME.get(div, div), date="", time="",
              home=home, away=away, ref="",
              oh=None, od=None, oa=None, o_over=None, o_under=None)
    try:
        a = engine.analyze_fixture(fx, data)
    except Exception as e:
        return dict(hata=str(e), div=div, home=home, away=away)
    if not a:
        return dict(hata="yeterli istatistik yok", div=div, home=home, away=away)

    tahmin = _tahmin(a)
    tahmin.sort(key=lambda t: -(t[1] or 0))
    gercek = _gerceklesen(g)

    # ana seçim: en yüksek olasılıklı, "tahmin" sayılan (>=58) ilk şey
    ana = None
    for label, p in tahmin:
        if p is not None and p >= 58 and label in gercek:
            ana = dict(etiket=label, olasilik=round(p, 1),
                       seviye=_sev(p), tuttu=bool(gercek[label]))
            break

    satirlar = []
    for label, p in tahmin:
        if label not in gercek:
            continue
        satirlar.append(dict(
            etiket=label, olasilik=round(p, 1), seviye=_sev(p),
            tuttu=bool(gercek[label]),
            beklenen=("#" if gercek[label] else "") ))

    korner_v2 = None
    v2 = (a["corners"].get("v2") or {})
    k2 = (v2.get("karar") or {})
    if k2.get("cizgi"):
        et = f"{k2['cizgi']} Korner Üst"
        anahtar = f"{float(k2['cizgi']):.1f} Korner Üst"
        if anahtar in gercek:
            korner_v2 = dict(cizgi=k2["cizgi"], olasilik=k2.get("olasilik"),
                             guven=v2.get("guven"), tuttu=bool(gercek[anahtar]))
    # model GEÇ dediyse ve gerçekten alt çıktıysa bu da bir başarı
    korner_gec = None
    if not k2.get("cizgi"):
        tc = gercek.get("toplam_korner")
        if tc is not None:
            korner_gec = dict(tuttu=tc <= 8.5, toplam=tc)

    return dict(
        div=div, league=DIV_NAME.get(div, div),
        home=home, away=away,
        skor=gercek.get("skor"), ilk_yari=gercek.get("ilk_yari"),
        toplam_korner=gercek.get("toplam_korner"), toplam_kart=gercek.get("toplam_kart"),
        ana=ana, satirlar=satirlar, korner_v2=korner_v2, korner_gec=korner_gec,
    )


# ------------------------------------------------------------------ önbellek
_HARITA = {"t": 0, "v": None}
_HARITA_TTL = 600          # 10 dk


def _harita_cache():
    if _HARITA["v"] is None or time.time() - _HARITA["t"] > _HARITA_TTL:
        _HARITA["v"] = gecmis_haritasi()
        _HARITA["t"] = time.time()
    return _HARITA["v"]


# ------------------------------------------------------------------ gün
def gun_dogrula(tarih="dun"):
    """
    tarih: 'dun' | 'dd/mm/yyyy'
    Dönen: özet + maç listesi
    """
    import datetime
    if tarih in (None, "", "dun", "dün"):
        d = datetime.date.today() - datetime.timedelta(days=1)
    else:
        p = tarih.split("/")
        d = datetime.date(int(p[2]), int(p[1]), int(p[0]))
    hedef = f"{d.day:02d}/{d.month:02d}/{d.year}"

    t0 = time.time()
    harita = _harita_cache()
    data = veri_kes(hedef)

    maclar = []
    for (div, hn, an), g in harita.items():
        if (g.get("Date") or "").strip() != hedef:
            continue
        if (g.get("FTHG") or "") == "" or (g.get("FTAG") or "") == "":
            continue
        maclar.append((div, g))

    sonuc = []
    for div, g in maclar:
        r = mac_dogrula(div, (g["HomeTeam"] or "").strip(), (g["AwayTeam"] or "").strip(), g, data)
        sonuc.append(r)

    # ---- özet
    ana_toplam = ana_tutan = 0
    sev = defaultdict(lambda: [0, 0])       # seviye -> [toplam, tutan]
    market = defaultdict(lambda: [0, 0])    # etiket -> [toplam, tutan]
    for r in sonuc:
        if r.get("hata"):
            continue
        x = r.get("ana")
        if x:
            ana_toplam += 1
            if x["tuttu"]:
                ana_tutan += 1
        for s in r.get("satirlar") or []:
            if s["olasilik"] < 58:
                continue
            sev[s["seviye"]][0] += 1
            market[s["etiket"]][0] += 1
            if s["tuttu"]:
                sev[s["seviye"]][1] += 1
                market[s["etiket"]][1] += 1

    k2t = k2h = 0
    for r in sonuc:
        v = r.get("korner_v2")
        if v:
            k2t += 1
            if v["tuttu"]:
                k2h += 1

    bitmis = [r for r in sonuc if not r.get("hata")]
    return dict(
        tarih=hedef, sure=round(time.time() - t0, 1),
        toplam_mac=len(bitmis),
        analiz_edilen=sum(1 for r in sonuc if not r.get("hata")),
        ana_toplam=ana_toplam, ana_tutan=ana_tutan,
        ana_oran=(round(ana_tutan / ana_toplam * 100, 1) if ana_toplam else None),
        seviyeler={k: dict(toplam=v[0], tutan=v[1],
                           oran=round(v[1] / v[0] * 100, 1) if v[0] else None)
                   for k, v in sev.items()},
        marketler={k: dict(toplam=v[0], tutan=v[1],
                           oran=round(v[1] / v[0] * 100, 1) if v[0] else None)
                   for k, v in sorted(market.items(), key=lambda kv: -sum(kv[1]))},
        korner_v2=dict(toplam=k2t, tutan=k2h,
                       oran=round(k2h / k2t * 100, 1) if k2t else None),
        maclar=sonuc,
    )


def hafta_dogrula(gun=7):
    """Son N günün toplam doğruluk tablosu."""
    import datetime
    gunler = []
    toplam = defaultdict(lambda: [0, 0])
    market = defaultdict(lambda: [0, 0])
    for i in range(1, gun + 1):
        d = datetime.date.today() - datetime.timedelta(days=i)
        t = f"{d.day:02d}/{d.month:02d}/{d.year}"
        try:
            s = gun_dogrula(t)
        except Exception:
            continue
        if not s["toplam_mac"]:
            continue
        gunler.append(dict(tarih=t, mac=s["toplam_mac"], ana_oran=s["ana_oran"],
                           ana_tutan=s["ana_tutan"], ana_toplam=s["ana_toplam"],
                           korner=s["korner_v2"]))
        for k, v in s["seviyeler"].items():
            toplam[k][0] += v["toplam"]
            toplam[k][1] += v["tutan"]
        for k, v in s["marketler"].items():
            market[k][0] += v["toplam"]
            market[k][1] += v["tutan"]
        toplam["_ana"][0] += s["ana_toplam"]
        toplam["_ana"][1] += s["ana_tutan"]
        if s["korner_v2"]["toplam"]:
            toplam["_k2"][0] += s["korner_v2"]["toplam"]
            toplam["_k2"][1] += s["korner_v2"]["tutan"]

    def oran(a):
        return round(a[1] / a[0] * 100, 1) if a[0] else None

    return dict(
        gun_sayisi=len(gunler),
        gunler=gunler,
        ana=dict(toplam=toplam["_ana"][0], tutan=toplam["_ana"][1], oran=oran(toplam["_ana"])),
        seviyeler={k: dict(toplam=v[0], tutan=v[1], oran=oran(v))
                   for k, v in toplam.items() if not k.startswith("_")},
        korner_v2=dict(toplam=toplam["_k2"][0], tutan=toplam["_k2"][1], oran=oran(toplam["_k2"])),
        marketler={k: dict(toplam=v[0], tutan=v[1], oran=oran(v))
                   for k, v in sorted(market.items(), key=lambda kv: -kv[1][0]) if v[0] >= 5},
    )


if __name__ == "__main__":
    import sys
    t = sys.argv[1] if len(sys.argv) > 1 else "dun"
    s = gun_dogrula(t)
    print(f"{s['tarih']} · {s['toplam_mac']} maç · {s['sure']}s")
    print(f"ana seçim: {s['ana_tutan']}/{s['ana_toplam']} = %{s['ana_oran']}")
    for k, v in s["seviyeler"].items():
        print(f"  {k}: {v['tutan']}/{v['toplam']} = %{v['oran']}")
    print("korner v2:", s["korner_v2"])
    for m, v in list(s["marketler"].items())[:6]:
        print(f"  {m}: {v['tutan']}/{v['toplam']} = %{v['oran']}")
