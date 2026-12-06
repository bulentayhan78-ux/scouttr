"""
ScoutTR - GOL BASKISI MOTORU
============================
Ana ekran icin 0-100 "gol baskisi puani" uretir ve maclari buna gore siralar.

TASARIM (tur 44)
----------------
  1. TEMEL OLASILIK : canli_tempo'nun KALIBRE EDILMIS p_gol'u.
  2. BASKI PUANI    : 0-100. Temel olasilik + gozlenen ivme.
     "Gercek gol olasiligi" ve "gol baskisi" AYRI sey kalir (prompt 7).

HICBIR VERI UYDURULMAZ
----------------------
xG, tehlikeli atak, ceza sahasi girisleri hicbir erisilebilir kaynakta yok.
Motor yalnizca su olculenleri kullanir:
    - mac ici istatistik : sut, isabetli sut, korner, hakimiyet, kart
    - anlik goruntu farki: istatistigin son ~10 dakikadaki ARTISI
    - skor + dakika + devre skoru

Guvenilirlik iki kademe:
    OLCUM  (kaynak == "olcum") -> mac ici istatistik gercekten var
    TAHMIN                     -> yalnizca skor + dakika + takim gucu
"""

import math
import time

SEVIYELER = [
    (85, "COK_GUCLU", "Çok güçlü gol sinyali"),
    (75, "GUCLU", "Güçlü gol sinyali"),
    (65, "YUKSELIYOR", "Gol ihtimali yükseliyor"),
    (50, "TAKIP", "Gol baskısı oluşuyor"),
    (0, "DUSUK", "Düşük gol baskısı"),
]

RENK = {
    "COK_GUCLU": "cok-guclu",
    "GUCLU": "guclu",
    "YUKSELIYOR": "yukseliyor",
    "TAKIP": "takip",
    "DUSUK": "dusuk",
}

GEREKLI_GOSTERGE = 2
GECMIS_MAX = 24
GECMIS_OMUR = 3600


def _f(x, d=0.0):
    try:
        if x is None or x == "":
            return d
        return float(x)
    except (TypeError, ValueError):
        return d


def _top(x):
    """dict(ev/dep/toplam) veya sayi -> toplam. Yoksa 0."""
    if x is None:
        return 0.0
    if isinstance(x, dict):
        v = _f(x.get("toplam"))
        if v:
            return v
        return _f(x.get("ev")) + _f(x.get("dep"))
    return _f(x)


def _saat_dk(clock):
    s = str(clock or "").strip().replace("'", "")
    if not s:
        return None
    s = s.replace("+", " ").split()
    try:
        d = int(s[0])
    except (ValueError, IndexError):
        return None
    return d if d > 0 else None


# ============================================================ anlik goruntuler
_GECMIS = {}
_GECMIS_KILIT = None


def _kilit():
    global _GECMIS_KILIT
    if _GECMIS_KILIT is None:
        import threading
        _GECMIS_KILIT = threading.Lock()
    return _GECMIS_KILIT


def goruntu_kaydet(mac_id, t):
    """Bir canli macin o anki sayaclarini kaydet."""
    if not mac_id:
        return
    dk = t.get("dakika")
    if not dk:
        return
    gol = t.get("gol") or {}
    kayit = (
        time.time(),
        int(dk),
        _top(t.get("sut")),
        _top(t.get("isabetli")),
        _top(t.get("korner")),
        abs(_f(gol.get("ev")) - _f(gol.get("dep"))),
    )
    with _kilit():
        liste = _GECMIS.setdefault(mac_id, [])
        if liste and liste[-1][1] == kayit[1]:
            liste[-1] = kayit
        else:
            liste.append(kayit)
        if len(liste) > GECMIS_MAX:
            del liste[0:len(liste) - GECMIS_MAX]


def _eski_temizle():
    simdi = time.time()
    with _kilit():
        for mid in list(_GECMIS.keys()):
            l = _GECMIS[mid]
            if not l or simdi - l[-1][0] > GECMIS_OMUR:
                _GECMIS.pop(mid, None)


def ivme(mac_id, simdi_dk, t=None):
    """Son ~10 dakikadaki ARTIS. Yeterli gecmis yoksa None."""
    with _kilit():
        liste = list(_GECMIS.get(mac_id) or [])
    if len(liste) < 2:
        return None
    simdi = liste[-1]
    hedef = simdi_dk - 10
    aday = None
    for kayit in liste[:-1]:
        if kayit[1] <= hedef:
            aday = kayit
            break
    if aday is None:
        aday = liste[0]
    pencere = simdi[1] - aday[1]
    if pencere < 4:
        return None
    return dict(
        pencere=pencere,
        sut=simdi[2] - aday[2],
        isabetli=simdi[3] - aday[3],
        korner=simdi[4] - aday[4],
    )


# ============================================================ puan hesabi
def seviye_bul(puan):
    for esik, kod, etiket in SEVIYELER:
        if puan >= esik:
            return kod, etiket
    return "DUSUK", "Düşük gol baskısı"


_P15_NORMAL_CACHE = {}


def _saatten_dakika(mac):
    """Baslama saatinden gecen dakika (TSI). Saat yoksa None."""
    try:
        import datetime as _d
        hm = str(mac.get("time") or "").strip()
        if ":" not in hm:
            return None
        hh, mm = hm.split(":")[:2]
        simdi = _d.datetime.now()
        bas = simdi.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
        dk = int((simdi - bas).total_seconds() / 60.0)
        if dk > 45:
            dk -= 15
        return dk if 0 < dk <= 120 else None
    except Exception:
        return None


def _p15_normal(dk):
    """NORMAL (0-0, esit guc) bir macta onumuzdeki 15 dk gol olasiligi (%).

    ONEMLI: bu deger canli_tempo'nun KENDI modelinden uretilir. Elle
    yazilmis bir sabit kullanmak yanlis olurdu — canli_tempo lam_15
    uzerinde ek duzeltmeler yapiyor (kalan dakikaya gore tavanlama vb).
    Elmayla elmayi karsilastirmak icin ayni fonksiyon cagrilir.
    """
    try:
        dk = int(dk)
    except (TypeError, ValueError):
        return 0.0
    if dk in _P15_NORMAL_CACHE:
        return _P15_NORMAL_CACHE[dk]
    try:
        import canli_tempo
        import engine as _eng
        m = dict(home="_NORM_A_", away="_NORM_B_", home_score=0, away_score=0,
                 clock="%d'" % dk, state="in", div="T1")
        t = canli_tempo.tahmin_hesapla(m, _eng)
        v = float(t.get("p_15") or 0.0) if t else 0.0
    except Exception:
        v = 0.0
    _P15_NORMAL_CACHE[dk] = v
    return v


def yogunluk_puan(yo):
    """Yogunluk (1.00 = NORMAL mac) -> 0-100 puan.

    Kalibrasyon (seviye bantlari gercekten kullanilsin diye):
        0.9x -> 40   1.0x -> 45 (NORMAL)   1.2x -> 56
        1.3x -> 61   1.5x -> 72            1.8x -> 88
        2.0x -> 99
    Yani "normalin %50 uzeri uretim" = sari, "%80 uzeri" = koyu yesil.
    """
    try:
        yo = float(yo)
    except (TypeError, ValueError):
        return 0.0
    return round(max(0.0, min(100.0, 45.0 + 54.0 * (yo - 1.0))), 1)


def _ortam_normal(dk):
    ora = max(3.0, dk) / 90.0
    return max(0.5, 25.0 * ora), max(0.3, 9.0 * ora), max(0.4, 10.0 * ora)


def baski_puani(row, t=None, mac_id=None):
    """0-100 GOL BASKISI puani + bilesen dokumu.

    TASARIM (tur 44, duzeltilmis)
    -----------------------------
    BASKI PUANI ile GERCEK GOL OLASILIGI ayri seylerdir (prompt 7 son paragraf):

      * GERCEK OLASILIK = kalibre edilmis p_gol  (kalan macta gol olasiligi)
      * BASKI PUANI     = "su anda ne kadar yogun baski var" -> 0-100

    Baski puani mac ici istatistigin NORMAL bir maca gore kac KAT oldugunu
    olcer (yogunluk). Boylece 80. dakikada az zamanda cok ureten takim
    yuksek baski alir, ama "gol olasiligi" ayri gosterilir.

    Istatistik yoksa (maclarin %96'si) baski YALNIZCA olasiliktan turetilir
    ve guven "Dusuk" olur. Uydurma istatistik yok.
    """
    t = t if t is not None else (row.get("tempo") or {})
    dk = _f(t.get("dakika")) or _saat_dk(row.get("clock")) or 0
    if not dk or dk <= 0:
        dk = _saatten_dakika(row) or 0
    if not dk or dk <= 0:
        # dakika hicbir yoldan okunamadi: siralama sonuna dussun
        return dict(
            puan=0.0, seviye="DUSUK", seviye_etiket="Dakika bilinmiyor",
            renk="dusuk", guven="Bilinmiyor", guven_kod="yok",
            kaynak="tahmin", olcum_var=False, yontem="yok",
            yari=0, yari_etiket="-", dakika=0,
            skor="%d-%d" % (int(_f(t.get("gol", {}).get("ev"))),
                            int(_f(t.get("gol", {}).get("dep")))),
            gercek_olasilik=_f(t.get("p_gol")), olasilik_15=_f(t.get("p_15")),
            bilesen={}, gostergeler=[], gecen_gosterge=0,
            dakika_yok=True,
            xg_yerine="maç içi veri yok",
        )

    olcum = (t.get("kaynak") == "olcum")
    p_gol = _f(t.get("p_gol"))
    p15 = _f(t.get("p_15"))

    bilesen = {}
    gosterge = []

    # --- 1) MAC ICI YOGUNLUK ------------------------------------------
    #     uretilen / bu dakikaya kadar normalde beklenen
    s_top = _top(t.get("sut"))
    i_top = _top(t.get("isabetli"))
    k_top = _top(t.get("korner"))

    yogunluk = None
    if olcum and s_top > 0:
        b_s, b_i, b_k = _ortam_normal(dk)
        o_sut = s_top / b_s
        o_isb = (i_top / b_i) if i_top else 0.0
        o_knr = (k_top / b_k) if k_top else 0.0
        # isabetli sut gole en yakin gosterge -> en agir
        yogunluk = o_sut * 0.30 + o_isb * 0.45 + o_knr * 0.25
        # DOMINANS: 18-3 gibi tek tarafli baski, 11-10'a gore daha tehlikeli.
        # Toplam ayni olsa bile bir takim tum uretimi yapiyorsa baskidir.
        _sut_d = _f((t.get("sut") or {}).get("ev")) if isinstance(t.get("sut"), dict) else 0.0
        _sut_d2 = _f((t.get("sut") or {}).get("dep")) if isinstance(t.get("sut"), dict) else 0.0
        if (_sut_d + _sut_d2) > 0:
            pay = max(_sut_d, _sut_d2) / (_sut_d + _sut_d2)
            if pay > 0.55:
                yogunluk *= (1.0 + 0.40 * (pay - 0.55))
                if pay >= 0.70:
                    gosterge.append(("baskı dağılımı",
                                     "%.0f%% tek takımda" % (pay * 100), True))
        gosterge.append(("isabetli şut", "%d (%.2f×)" % (int(i_top), o_isb), o_isb >= 1.25))
        gosterge.append(("toplam şut", "%d (%.2f×)" % (int(s_top), o_sut), o_sut >= 1.25))
        gosterge.append(("korner", "%d (%.2f×)" % (int(k_top), o_knr), o_knr >= 1.30))
        bilesen["yogunluk"] = round(yogunluk, 2)
        bilesen["yogunluk_puan"] = yogunluk_puan(yogunluk)
    else:
        bilesen["yogunluk"] = None
        bilesen["yogunluk_puan"] = None

    # --- 2) IVME: son ~10 dakikadaki ARTIS ----------------------------
    iv = ivme(mac_id or row.get("id"), dk, t)
    iv_yog = None
    if iv:
        ora = iv["pencere"] / 90.0
        b_s = max(0.6, 25.0 * ora)
        b_i = max(0.3, 9.0 * ora)
        h_s = max(0.0, iv["sut"]) / b_s
        h_i = max(0.0, iv["isabetli"]) / b_i
        iv_yog = h_s * 0.45 + h_i * 0.55
        bilesen["ivme"] = round(iv_yog, 2)
        bilesen["ivme_puan"] = yogunluk_puan(iv_yog)
        bilesen["ivme_pencere"] = iv["pencere"]
        bilesen["ivme_sut"] = int(iv["sut"])
        bilesen["ivme_isabetli"] = int(iv["isabetli"])
        gosterge.append(("son %d dk şut artışı" % iv["pencere"],
                         "+%d şut / +%d isabetli" % (int(iv["sut"]), int(iv["isabetli"])),
                         h_s >= 1.2 or h_i >= 1.2))
    else:
        bilesen["ivme"] = None
        bilesen["ivme_puan"] = None

    # --- 3) MAC DURUMU (taktiksel duzeltme, +/-6 puan) ----------------
    gol = t.get("gol") or {}
    hs, as_ = _f(gol.get("ev")), _f(gol.get("dep"))
    fark = abs(hs - as_)
    durum = 0.0
    if fark == 0:
        durum = 4.0 if dk >= 25 else 0.0
        gosterge.append(("skor durumu", "beraberlik — iki takım da risk alabilir", True))
    elif fark == 1:
        durum = 2.0
        gosterge.append(("skor durumu", "1 fark — geride kalan baskı kurar", True))
    elif fark >= 3:
        durum = -4.0
        gosterge.append(("skor durumu", "3+ fark — oyun yavaşlar", False))

    kr = _f(t.get("kirmizi"))
    if kr >= 1:
        durum -= 1.5
    bilesen["durum"] = round(durum, 1)

    yari = 1 if dk <= 45 else 2
    bilesen["olasilik"] = round(p_gol, 1)
    bilesen["olasilik_15"] = round(p15, 1)

    # --- 4) BIRLESTIR -------------------------------------------------
    if yogunluk is not None and iv_yog is not None:
        # en fazla kanit: yogunluk %70, ivme %30
        puan = yogunluk_puan(yogunluk) * 0.70 + yogunluk_puan(iv_yog) * 0.30
        yontem = "olcum+ivme"
    elif yogunluk is not None:
        puan = yogunluk_puan(yogunluk)
        yontem = "olcum"
    else:
        # Istatistik YOK (maclarin ~%96'si).
        # Baski puani = "onumuzdeki 15 dakikada gol olasiligi" (p_15),
        # kalibre modelden. Uydurma yok, dogrudan yorumlanabilir sayi.
        # p_gol KULLANILMAZ: 30. dakikada 60 dk kaldigi icin dogal olarak
        # yuksektir — "su anki baski" degil "kalan mac olasiligi"dir.
        # AYNI OLCek (tur 44): olcum grubunda puan "normalin kac kati"
        # uzerinden hesaplaniyor. Tahmin grubunda da AYNI mantik kullanilir:
        # modelin p_15'i, normal bir macin p_15'ine bolunur. Boylece iki grup
        # ayni anlamda puan alir - "%45 tahmin" ile "%45 olcum" ayni seydir.
        baz15 = _p15_normal(dk)
        if baz15 > 0 and p15 > 0:
            oran = p15 / baz15
            puan = yogunluk_puan(oran)
            bilesen["p15_oran"] = round(oran, 2)
            gosterge.append(("15 dk gol olasılığı",
                             "%%%.1f (normalin %.2f×i)" % (p15, oran), oran >= 1.25))
        else:
            puan = 0.0
            gosterge.append(("15 dk gol olasılığı", "%%%.1f" % p15, p15 >= 40))
        puan = min(70.0, puan)               # TAHMIN: tavan 70
        yontem = "olasilik"

    puan = max(0.0, min(100.0, puan + durum))

    # --- 5) GUVENILIRLIK ----------------------------------------------
    gecen = sum(1 for g in gosterge if g[2])
    if olcum and iv and gecen >= 3:
        guven, guven_kod = "Yüksek", "yuksek"
    elif gecen >= 2:
        guven, guven_kod = "Orta", "orta"
    else:
        guven, guven_kod = "Düşük", "dusuk"

    # --- 6) SEVIYE + RENK ---------------------------------------------
    kod, etiket = seviye_bul(puan)

    # prompt 17: tek gostergeyle GUCLU sinyal yok
    if kod in ("GUCLU", "COK_GUCLU") and gecen < GEREKLI_GOSTERGE:
        kod = "YUKSELIYOR"
        etiket = "Gol ihtimali yükseliyor (tek gösterge — doğrulanmadı)"
        puan = min(puan, 74.0)

    # istatistiksiz macta COK_GUCLU iddia edilmez
    if not olcum and kod == "COK_GUCLU":
        kod = "GUCLU"
        etiket = "Güçlü gol sinyali (tahmin — maç içi veri yok)"

    return dict(
        puan=round(puan, 1),
        seviye=kod,
        seviye_etiket=etiket,
        renk=RENK.get(kod, "dusuk"),
        guven=guven,
        guven_kod=guven_kod,
        kaynak="olcum" if olcum else "tahmin",
        olcum_var=bool(olcum),
        yontem=yontem,
        yari=yari,
        yari_etiket=("İlk yarı" if yari == 1 else "İkinci yarı"),
        dakika=int(dk),
        skor="%d-%d" % (int(hs), int(as_)),
        gercek_olasilik=round(p_gol, 1),
        olasilik_15=round(p15, 1),
        bilesen=bilesen,
        gostergeler=[dict(ad=a, deger=b, gecti=c) for a, b, c in gosterge],
        gecen_gosterge=gecen,
        xg_yerine=("ölçülmüş vekil gösterge: şut/isabetli/korner yoğunluğu"
                   if olcum else "maç içi veri yok — vekil gösterge hesaplanamadı"),
    )


# ============================================================ sinyal takibi
_SINYAL = {}
_SINYAL_KILIT = None
_GECMIS_LISTE = []
SINYAL_OMUR = 45 * 60


def _skilit():
    global _SINYAL_KILIT
    if _SINYAL_KILIT is None:
        import threading
        _SINYAL_KILIT = threading.Lock()
    return _SINYAL_KILIT


def sinyal_isle(rows):
    """Sinyalleri acar/kapatir, gecmisi gunceller (prompt 8 ve 13)."""
    simdi = time.time()
    olaylar = []

    with _skilit():
        for row in rows:
            b = row.get("baski")
            if not b:
                continue
            mid = row.get("id")
            if not mid:
                continue
            dk = b.get("dakika") or 0
            skor = b.get("skor")
            aktif = _SINYAL.get(mid)

            if aktif is not None:
                if skor != aktif["skor"]:
                    aktif["durum"] = "gol"
                    aktif["gol_dk"] = dk
                    aktif["gecen_dk"] = dk - aktif["dk"]
                    aktif["basari"] = True
                    for w in (5, 10, 15):
                        if 0 <= aktif["gecen_dk"] <= w:
                            aktif["basar_%d" % w] = True
                    olaylar.append(dict(tur="gol_geldi", mac=row.get("name"),
                                        dakika=dk, gecen=aktif["gecen_dk"],
                                        puan=aktif["puan"]))
                    _GECMIS_LISTE.append(aktif)
                    _SINYAL.pop(mid, None)
                    continue

                if simdi - aktif["t"] > SINYAL_OMUR:
                    aktif["durum"] = "suresi_doldu"
                    aktif["basari"] = False
                    olaylar.append(dict(tur="suresi_doldu", mac=row.get("name"),
                                        dakika=dk, puan=aktif["puan"]))
                    _GECMIS_LISTE.append(aktif)
                    _SINYAL.pop(mid, None)
                    continue

            seviye = b.get("seviye")
            if seviye in ("GUCLU", "COK_GUCLU"):
                if aktif is None:
                    _SINYAL[mid] = dict(
                        id=mid, mac=row.get("name"),
                        lig=row.get("lig_not") or row.get("lig"),
                        dk=dk, skor=skor, puan=b["puan"], seviye=seviye,
                        olasilik=b.get("gercek_olasilik"), guven=b.get("guven"),
                        kaynak=b.get("kaynak"), yari=b.get("yari"),
                        t=simdi, durum="acik", basari=None,
                        gecen_dk=None, gol_dk=None,
                        basar_5=False, basar_10=False, basar_15=False,
                    )
                    olaylar.append(dict(tur="sinyal", mac=row.get("name"),
                                        dakika=dk, puan=b["puan"], seviye=seviye))
                else:
                    if b["puan"] - aktif["puan"] >= 8 and seviye != aktif["seviye"]:
                        aktif["puan"] = b["puan"]
                        aktif["seviye"] = seviye
                        aktif["t"] = simdi
                        olaylar.append(dict(tur="yukseldi", mac=row.get("name"),
                                            dakika=dk, puan=b["puan"]))
                    elif b["puan"] < aktif["puan"] - 15:
                        aktif["durum"] = "baski_dustu"
                        aktif["basari"] = False
                        olaylar.append(dict(tur="baski_dustu", mac=row.get("name"),
                                            dakika=dk, puan=b["puan"]))
                        _GECMIS_LISTE.append(aktif)
                        _SINYAL.pop(mid, None)
            elif aktif is not None and b["puan"] < aktif["puan"] - 15:
                aktif["durum"] = "baski_dustu"
                aktif["basari"] = False
                olaylar.append(dict(tur="baski_dustu", mac=row.get("name"),
                                    dakika=dk, puan=b["puan"]))
                _GECMIS_LISTE.append(aktif)
                _SINYAL.pop(mid, None)

    return olaylar


def sinyal_gecmisi(n=50):
    with _skilit():
        return list(reversed(_GECMIS_LISTE[-n:]))


def acik_sinyaller():
    with _skilit():
        return [dict(v) for v in _SINYAL.values()]


def basari_ozet():
    """Basari oranlari - yari, pencere, seviye bazinda (prompt 13)."""
    with _skilit():
        hepsi = list(_GECMIS_LISTE)
    yarim = [s for s in hepsi if s.get("basari") is not None]
    n = len(yarim)
    out = dict(toplam_sinyal=len(hepsi), degerlendirilen=n)
    if n == 0:
        out["not"] = "Henüz değerlendirilmiş sinyal yok."
        out["yeterli_veri"] = False
        return out

    def oran(alt):
        if not alt:
            return None
        return round(100.0 * sum(1 for s in alt if s.get("basari")) / len(alt), 1)

    out["genel"] = oran(yarim)
    out["ilk_yari"] = oran([s for s in yarim if s.get("yari") == 1])
    out["ikinci_yari"] = oran([s for s in yarim if s.get("yari") == 2])
    out["ilk_yari_n"] = len([s for s in yarim if s.get("yari") == 1])
    out["ikinci_yari_n"] = len([s for s in yarim if s.get("yari") == 2])
    for w in (5, 10, 15):
        alt = [s for s in yarim if s.get("basar_%d" % w)]
        out["dk_%d" % w] = oran(alt) or 0.0
        out["dk_%d_n" % w] = len(alt)
    for kod in ("COK_GUCLU", "GUCLU"):
        alt = [s for s in yarim if s.get("seviye") == kod]
        out[kod.lower()] = oran(alt)
        out[kod.lower() + "_n"] = len(alt)
    out["sahte_sinyal"] = len([s for s in yarim if not s.get("basari")])
    out["yeterli_veri"] = n >= 30
    if not out["yeterli_veri"]:
        out["not"] = ("Yalnızca %d sinyal değerlendirildi. "
                      "Oranlar KESİN değildir — 30 sinyalden sonra anlamlı olur." % n)
    return out


# ============================================================ siralama
def sirala(rows):
    """Gol baskisina gore yuksekten dusuge (prompt 11).

    SAF yuzde sirasi: %92 her zaman %48'in ustunde. Olcum/tahmin yalnizca
    etikettir, siralama kriteri DEGILDIR. Dakikasi bilinmeyenler en sonda.
    """
    def anahtar(r):
        # SAF YUZDE SIRASI (tur 45): en yuksek puan her zaman en ustte.
        # ONCEDEN once "olcum" grubu geliyordu; bu yuzden %40'lik bir
        # olcumlu mac, %70'lik tahminli macin ustune cikabiliyordu.
        # Artik olcum/tahmin yalnizca ETIKET, siralama kriteri degil.
        b = r.get("baski") or {}
        if b.get("dakika_yok"):
            return (-1.0,)
        return (float(b.get("puan") or 0.0),)

    return sorted(rows, key=anahtar, reverse=True)


def ozet(rows):
    """Ana ekran ust bolumu (prompt 16)."""
    olcum = [r for r in rows if (r.get("baski") or {}).get("olcum_var")]
    guclu = [r for r in rows if (r.get("baski") or {}).get("seviye") in ("GUCLU", "COK_GUCLU")]
    return dict(
        toplam=len(rows),
        olcumlu=len(olcum),
        tahminli=len(rows) - len(olcum),
        guclu=len([r for r in guclu if r["baski"]["seviye"] == "GUCLU"]),
        cok_guclu=len([r for r in guclu if r["baski"]["seviye"] == "COK_GUCLU"]),
        ilk_yari=len([r for r in rows if (r.get("baski") or {}).get("yari") == 1]),
        ikinci_yari=len([r for r in rows if (r.get("baski") or {}).get("yari") == 2]),
    )
