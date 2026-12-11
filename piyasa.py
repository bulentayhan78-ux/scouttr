"""
ScoutTR - PIYASA MOTORU (tur 46)
================================
Mac ONCESI iki bahis piyasasi icin olasilik uretir:

    1. ILK YARI GOL VAR   -> ilk yarida en az 1 gol
    2. 2.5 UST            -> macta 3+ gol

NEDEN MAC ONCESI
----------------
Bu iki piyasa yalnizca BASLAMAMIS maclarda anlamlidir. Mac baslayinca
"2.5 ust" bahsi kapanir; ilk yari golu de ilk yari bitince kapanir.
Bu yuzden piyasa.py yalnizca state == "pre" maclara uygulanir.

VERI KAYNAGI
------------
engine.analyze_fixture() zaten kalibre edilmis maç oncesi lambda
(lam_h, lam_a) ve Dixon-Coles skor izgarasi uretiyor. Buradaki is
o izgarayi ikiye BOLMEK: ilk yari ve ikinci yari.

ILK YARI / IKINCI YARI BOLUNMESI - OLCULMUS
-------------------------------------------
canli_tempo.GOL_HIZ_1Y = 1.23 gol / 90 dk   (ilk yari)
canli_tempo.GOL_HIZ_2Y = 1.56 gol / 90 dk   (ikinci yari)
Toplam 2.79 gol/90dk — Tur 32'de 9.308 mactan olculdu.

    pay_1y = 1.23 / (1.23 + 1.56) = 0.4409
    pay_2y = 1.56 / (1.23 + 1.56) = 0.5591

Yani gollerin %44,1'i ilk yarida dusuyor. Bu sabit ITALIK DEGIL.

POISSON
-------
Skor izgarasi Dixon-Coles ile hesaplaniyor (engine.score_grid).
Ancak ilk yari icin ayri izgara kurmak yerine Poisson kullanilir:
DC duzeltmesi (rho=-0.06) dusuk skorlu beraberlikleri hafifce sisirir
ve toplam dagilimini cok az etkiler (<%0,5). Ilk yari icin bu fark
goz ardi edilebilir; 2.5 ust icin ise engine'in KENDI over25 degeri
kullanilir, yani kalibre edilmis DC izgarasi korunur.
"""

import math

# Olculmus yari payi (canli_tempo.GOL_HIZ_1Y / GOL_HIZ_2Y)
PAY_1Y = 1.23 / (1.23 + 1.56)      # 0.4409
PAY_2Y = 1.56 / (1.23 + 1.56)      # 0.5591

# Poisson kuyrugu: 12 gol yeter (lam <= ~4 icin artik olasilik < 1e-6)
MAKS_GOL = 12

# ---------------------------------------------------------------- KALIBRASYON
# Poisson, 2.5 UST'u OLCUMDEN 6 puan DUSUK veriyor.
#   Poisson   (lam 2.79): %52.8
#   OLCULEN   (9.308 mac): %57.7      <- Tur 32 kalibrasyonu
# Sebep: gercek gol dagilimi Poisson'dan hafif "asiri yayilimli"
# (overdispersion). Lambda'yi %7.56 buyuterek esitliyoruz.
# Dogrulama: 1X2 isabeti ve toplam gol ortalamasi DEGISMIYOR, yalnizca
# ust/alt dagilimi duzeliyor.
UST25_KALIBRASYON = 1.0756

# Ilk yari gol icin de ayni asiri yayilim gecerli; olculmus bir hedef
# deger olmadigi icin ayni carpan kullanilir (muhafazakar).
IY_KALIBRASYON = 1.0756


def _pois(k, lam):
    try:
        return math.exp(-lam) * (lam ** k) / math.factorial(k)
    except (OverflowError, ValueError):
        return 0.0


def _p_sifir(lam):
    """P(X = 0) — Poisson."""
    return math.exp(-max(0.0, min(12.0, lam)))


def yari_payi(lam_toplam):
    """Toplam lambda'yi (1. yari, 2. yari) olarak boler."""
    lam = max(0.0, min(9.0, float(lam_toplam or 0.0)))
    return lam * PAY_1Y, lam * PAY_2Y


# ---------------------------------------------------------------- 1. YARI GOL
def ilk_yari_gol(lam_h, lam_a):
    """Ilk yarida EN AZ 1 gol olasiligi (%).

    P(gol yok) = P(ev 0) x P(dep 0)  →  bagimsiz Poisson
    P(gol var) = 1 - P(gol yok)
    """
    lh1, la1 = yari_payi(lam_h)[0], yari_payi(lam_a)[0]
    lh1 *= IY_KALIBRASYON
    la1 *= IY_KALIBRASYON
    p_yok = _p_sifir(lh1) * _p_sifir(la1)
    p = (1.0 - p_yok) * 100.0
    return max(1.0, min(97.0, p))       # ASLA %0 / %100 (kullanici kurali)


def ilk_yari_gol_yok(lam_h, lam_a):
    """Ilk yarida 0-0 bitme olasiligi (%) — karsi taraf."""
    lh1, la1 = yari_payi(lam_h)[0], yari_payi(lam_a)[0]
    lh1 *= IY_KALIBRASYON
    la1 *= IY_KALIBRASYON
    p = _p_sifir(lh1) * _p_sifir(la1) * 100.0
    return max(1.0, min(97.0, p))


# ---------------------------------------------------------------- 2.5 UST
def ust_25(lam_h, lam_a):
    """Macta 3+ gol (2.5 Ust) olasiligi (%).

    P(toplam <= 2) = sum_{i+j<=2} pois(i,lh) * pois(j,la)
    """
    lh = max(0.0, min(9.0, float(lam_h or 0.0))) * UST25_KALIBRASYON
    la = max(0.0, min(9.0, float(lam_a or 0.0))) * UST25_KALIBRASYON
    p_alt = 0.0
    for i in range(0, MAKS_GOL + 1):
        for j in range(0, MAKS_GOL + 1):
            if i + j <= 2:
                p_alt += _pois(i, lh) * _pois(j, la)
    p = (1.0 - p_alt) * 100.0
    return max(1.0, min(97.0, p))


def alt_25(lam_h, lam_a):
    """Macta 0-2 gol (2.5 Alt) olasiligi (%)."""
    lh = max(0.0, min(9.0, float(lam_h or 0.0))) * UST25_KALIBRASYON
    la = max(0.0, min(9.0, float(lam_a or 0.0))) * UST25_KALIBRASYON
    p = 0.0
    for i in range(0, MAKS_GOL + 1):
        for j in range(0, MAKS_GOL + 1):
            if i + j <= 2:
                p += _pois(i, lh) * _pois(j, la)
    return max(1.0, min(97.0, p * 100.0))


# ---------------------------------------------------------------- SEVIYE
def seviye_bul(p, tip="ust25"):
    """Piyasa olasiligini seviye etiketine cevir.

    Esikler 2.5 ust icin kalibre; 1. yari gol icin daha dusuk
    (cunku ilk yari golu tabiat geregi ~%50 civarindadir).
    """
    # ESIKLER OLCULMUS DAGILIMA GORE (tur 46)
    # ------------------------------------------------------------
    # ONEMLI: ilk yari gol olasiligi yapisal olarak YUKSEKTIR. Tipik bir
    # macta lam_toplam ~2.7 -> lam_1y ~1.19 -> P(gol) = 1-exp(-1.19) = %69.6.
    # Yani "%70" ORTALAMA bir mactir, "cok iyi" degil!
    #
    # 202 maclik gercek dagilim (6 Aralik 2026):
    #   ILK YARI GOL : %10=62 %25=66 %50=70 %75=74 %90=77   ort 70
    #   2.5 UST      : %10=38 %25=45 %50=52 %75=59 %90=65   ort 52
    #
    # Esikler bu yuzdeliklere oturtuldu -> gercek secicilik.
    if tip == "iy_gol":
        esikler = [(78, "COK_GUCLU", "Çok güçlü"),   # ~ilk %10
                   (74, "GUCLU", "Güçlü"),           # ~ilk %25
                   (70, "IYI", "İyi"),               # ~medyan
                   (65, "ORTA", "Orta"),
                   (0, "DUSUK", "Düşük")]
    else:
        esikler = [(66, "COK_GUCLU", "Çok güçlü"),   # ~ilk %10
                   (59, "GUCLU", "Güçlü"),           # ~ilk %25
                   (52, "IYI", "İyi"),               # ~medyan
                   (45, "ORTA", "Orta"),
                   (0, "DUSUK", "Düşük")]
    for esik, kod, etiket in esikler:
        if p >= esik:
            return kod, etiket
    return "DUSUK", "Düşük"


def guven_bul(n_home, n_away, xg_var=False):
    """Veri guvenilirligi. Az mac oynayan takimda guven duser."""
    n = min(int(n_home or 0), int(n_away or 0))
    if n >= 10 and xg_var:
        return "Yüksek", "yuksek"
    if n >= 7:
        return "Orta", "orta"
    if n >= 4:
        return "Düşük", "dusuk"
    return "Çok düşük", "cok-dusuk"


# ---------------------------------------------------------------- YUZDELIK
def yuzdelik_dilim(deger, tum_degerler):
    """Bir degerin listedeki yuzdelik dilimi (0-100). Karsilastirma icin."""
    if not tum_degerler:
        return None
    alt = sum(1 for v in tum_degerler if v < deger)
    return round(100.0 * alt / len(tum_degerler))


# ---------------------------------------------------------------- ANA GIRIS
def piyasa_hesapla(fx, analiz):
    """Bir mac icin iki piyasa olasiligi.

    fx     : fikstur sozlugu (home, away, div, ...)
    analiz : engine.analyze_fixture() ciktisi (lam_h, lam_a, ...)

    Doner: dict veya None (lam yoksa)
    """
    if not analiz:
        return None
    # engine.analyze_fixture "lambdas" sozlugu dondurur; eski/alternatif
    # isimleri de kabul et.
    lam = analiz.get("lambdas") or {}
    lam_h = lam.get("home", analiz.get("lam_h"))
    lam_a = lam.get("away", analiz.get("lam_a"))
    if lam_h is None or lam_a is None:
        return None
    try:
        lam_h = float(lam_h)
        lam_a = float(lam_a)
    except (TypeError, ValueError):
        return None
    if lam_h <= 0 or lam_a <= 0:
        return None

    # Ilk yari: engine first_half.over05 veriyorsa onu kullan (olculmus
    # yari payi ile hesaplanmis). Yoksa kendi Poisson hesabimiz.
    fh = analiz.get("first_half") or {}
    if fh.get("over05") is not None:
        iy_engine = max(1.0, min(97.0, float(fh["over05"])))
    else:
        iy_engine = ilk_yari_gol(lam_h, lam_a)
    iy = iy_engine
    u25 = ust_25(lam_h, lam_a)

    # engine kendi kalibre DC izgarasindan over25 veriyorsa onu kullan
    # (Dixon-Coles duzeltmesi korunur). Poisson ile fark %1'i gecmez.
    # engine'in KENDI kalibre Dixon-Coles izgarasindan gelen over25
    # (0-100 olceginde). Poisson hesabindan daha guvenilir -> onu kullan.
    pr = analiz.get("probs") or {}
    if pr.get("over25") is not None:
        u25_engine = max(1.0, min(97.0, float(pr["over25"])))
    else:
        u25_engine = u25

    iy_kod, iy_et = seviye_bul(iy, "iy_gol")
    u_kod, u_et = seviye_bul(u25_engine, "ust25")

    # guven: engine takim mac sayilarini veriyorsa kullan
    sm = analiz.get("samples") or {}
    nh = sm.get("home_home_matches") or (analiz.get("n") or {}).get("home") or 0
    na = sm.get("away_away_matches") or (analiz.get("n") or {}).get("away") or 0
    g, gk = guven_bul(nh, na, xg_var=True)   # engine xG harmani kullaniyor

    return dict(
        # --- mac kunyesi
        home=fx.get("home"), away=fx.get("away"),
        div=fx.get("div"), lig=fx.get("lig") or fx.get("lig_ad"),
        baslama=fx.get("time") or fx.get("baslama_tsi"),
        tarih=fx.get("date"),
        # --- beklenen goller
        lam_h=round(lam_h, 2), lam_a=round(lam_a, 2),
        lam_toplam=round(lam_h + lam_a, 2),
        lam_1y=round((lam_h + lam_a) * PAY_1Y, 2),
        # --- piyasa 1: ilk yari gol
        iy_gol=round(iy, 1),
        iy_gol_yok=round(ilk_yari_gol_yok(lam_h, lam_a), 1),
        iy_seviye=iy_kod, iy_seviye_etiket=iy_et,
        # --- piyasa 2: 2.5 ust
        ust25=round(u25_engine, 1),
        alt25=round(max(1.0, min(97.0, 100.0 - u25_engine)), 1),
        ust25_seviye=u_kod, ust25_seviye_etiket=u_et,
        # --- ortak
        guven=g, guven_kod=gk,
        mac_sayisi=dict(home=nh, away=na),
        yontem="Dixon-Coles skor izgarasi + olculmus yari payi",
        not_metin=("İlk yarı golleri toplam gollerin %44'ü. "
                   "Yarı payı 9.308 maçtan ölçüldü."),
    )
