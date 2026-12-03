"""
ScoutTR — Futbol Analiz Motoru
Veri kaynakları (ücretsiz, key gerektirmez):
  - football-data.co.uk : fikstür + sonuçlar + xG/korner/kart/hakem/oran (CSV)
  - Google News RSS     : "neler konuşuluyor" haber akışı

Model: Poisson (Dixon-Coles düzeltmeli) gol modeli + korner/kart Poisson + piyasa değeri (edge) hesabı.
Tüm çıktılar OLASILIK bazlıdır; kesinlik iddiası yoktur.
"""
import csv, io, math, os, time, json, unicodedata, urllib.request, urllib.parse, re
import datetime as _dt0
import xml.etree.ElementTree as ET
from collections import defaultdict, Counter

try:
    import squads
except Exception:
    squads = None

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "cache")
os.makedirs(CACHE, exist_ok=True)

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
FD_URL = "https://www.football-data.co.uk"

DIVS = {
    "E0": "Premier League", "E1": "Championship", "E2": "League One", "E3": "League Two",
    "EC": "National League", "SP1": "La Liga", "SP2": "La Liga 2", "I1": "Serie A",
    "I2": "Serie B", "D1": "Bundesliga", "D2": "2. Bundesliga", "F1": "Ligue 1",
    "N1": "Eredivisie", "P1": "Primeira Liga", "T1": "Süper Lig", "B1": "Belçika Pro Lig",
    "G1": "Yunanistan Süper Lig", "SC0": "İskoçya Premiership",
}

# --- sadece ESPN'den gelen ligler: fikstur var, gecmis istatistik YOK ---
SPORTOTO_DIVS = {
    "ARG1": "Arjantin Ligi", "BRA1": "Brezilya Serie A", "MEX1": "Meksika Liga MX",
    "USA1": "MLS", "CHN1": "Çin Süper Ligi", "JPN1": "Japonya J.League",
    "AUS1": "Avustralya A-League", "AUT1": "Avusturya Bundesliga",
    "SUI1": "İsviçre Süper Ligi", "DEN1": "Danimarka Süperliga",
    "NOR1": "Norveç Eliteserien", "SWE1": "İsveç Allsvenskan",
    "CZE1": "Çekya Ligi", "ROU1": "Romanya Liga 1", "RUS1": "Rusya Premier Ligi",
    "ISR1": "İsrail Premier Ligi", "IRL1": "İrlanda Premier", "WAL1": "Galler Premier",
    "RSA1": "Güney Afrika Premiership", "KSA1": "Suudi Pro Ligi",
    "IND1": "Hindistan Süper Ligi", "IDN1": "Endonezya Süper Ligi",
    "THA1": "Tayland Ligi 1",
    "WCQ": "Dünya Kupası Elemeleri", "UCL": "Şampiyonlar Ligi",
    "UEL": "Avrupa Ligi", "UECL": "Konferans Ligi",
    "FAC": "FA Cup", "LCUP": "Carabao Cup", "DFBP": "DFB-Pokal",
    "KNVB": "KNVB Beker", "LIB": "Copa Libertadores",
    "CCC": "CONCACAF Şampiyonlar", "ACLE": "AFC Şampiyonlar Ligi",
    # --- tur 29: ulke kupalari + eleme turlari ---
    "ESPC": "İspanya Kral Kupası", "ITAC": "İtalya Kupası",
    "FRAC": "Fransa Kupası", "ENGT": "EFL Trophy",
    "UCLQ": "Şampiyonlar Ligi Elemeleri", "UELQ": "Avrupa Ligi Elemeleri",
    "USC": "UEFA Süper Kupa", "MEXC": "Meksika Kupası",
    "USOC": "ABD Open Cup", "ARGC": "Arjantin Kupası",
    # --- tur 30: alt ligler ---
    "N2": "Hollanda 1. Ligi", "F2": "Fransa Ligue 2",
    "E5": "İngiltere National League", "T2": "Türkiye 1. Lig",
    # --- tur 35: Mackolik kaynakli ligler (ESPN'de YOK) ---
    "ZTK": "Ziraat Türkiye Kupası", "UZB1": "Özbekistan Süper Lig",
    "IRN1": "İran Pro Ligi", "BUL1": "Bulgaristan 1. Lig",
    "CRO1": "Hırvatistan 1. HNL", "SVN1": "Slovenya 1. SNL",
    "HUN1": "Macaristan NB I", "ALB1": "Arnavutluk Süper Lig",
    "CYP1": "Kıbrıs 1. Lig", "UAE1": "BAE Körfez Ligi",
    "QAT1": "Katar Yıldızlar Ligi", "IRQ1": "Irak Ligi",
    "KUW1": "Kuveyt 1. Lig", "JOR1": "Ürdün Pro Lig",
    "LBN1": "Lübnan Premier Lig", "OMN1": "Umman Pro Lig",
    "BHR1": "Bahreyn Premier Lig", "POLC": "Polonya Kupası",
    "UGA1": "Uganda Premier Lig", "ZAM1": "Zambiya Süper Lig",
    "CMR1": "Kamerun Elit Ligi", "MYA1": "Myanmar Ulusal Lig",
    "ISR2": "İsrail A Ligi", "ROUC": "Romanya Kupası",
    "DENC": "Danimarka Kupası", "SUIC": "İsviçre Kupası",
    "MKMIS": "Diğer (Mackolik)",
    "I3": "İtalya Serie C", "MYS1": "Malezya Süper Ligi",
    "SGP1": "Singapur Premier Ligi",
    # --- tur 34 ---
    "ACL2": "AFC Şampiyonlar Ligi 2", "U17WC": "U17 Dünya Kupası",
    "URU1": "Uruguay Ligi", "PAR1": "Paraguay Ligi", "BOL1": "Bolivya Ligi",
    "HON1": "Honduras Ligi", "GUA1": "Guatemala Ligi",
    "MEX2": "Meksika 2. Lig", "ARG2": "Arjantin 2. Lig",
    "BRA2": "Brezilya Serie B", "CLUBF": "Kulüp Dostluk",
}
DIVS.update(SPORTOTO_DIVS)

# Kupa maclari: takim istatistigi ana lig verisinden alinir.
# Ornek: Espana Kral Kupasi maci -> SP1 + SP2 havuzunda ara.
KUPA_KAYNAK = {
    "ESPC": ("SP1", "SP2"),   # Ispanya Kral Kupasi
    "ITAC": ("I1", "I2"),     # Italya Kupasi
    "FRAC": ("F1", "F2"),     # Fransa Kupasi
    "ENGT": ("E0", "E1", "E2", "E3"),   # EFL Trophy
    "USC":  ("E0", "SP1", "I1", "D1", "F1"),
    "ARGC": ("ARG1",), "MEXC": ("MEX1",), "USOC": ("USA1",),
    "UCLQ": ("E0", "SP1", "I1", "D1", "F1", "N1", "P1", "B1"),
    "UELQ": ("E0", "SP1", "I1", "D1", "F1", "N1", "P1", "B1"),
    "DFBP": ("D1", "D2"),      # Almanya Kupasi
    "KNVB": ("N1",),           # Hollanda Kupasi
    "FAC":  ("E0", "E1", "E2", "E3"),   # FA Cup
    "LCUP": ("E0", "E1", "E2", "E3"),   # Carabao Cup
    "ZTK":  ("T1", "T2"),       # Ziraat Turkiye Kupasi (tur 35)
}

BIG5 = {"E0", "SP1", "I1", "D1", "F1"}

# ---------------------------------------------------------------- yardımcılar

_GET_PARALEL = {"acik": False}


def _indir(url):
    """Tek dosya indir (paralel havuzda da kullanılır)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return r.read()


def _get(url, path, max_age=3600 * 6):
    """Disk cache'li indirme."""
    if os.path.exists(path) and (time.time() - os.path.getmtime(path)) < max_age:
        return open(path, "rb").read()
    data = _indir(url)
    try:
        open(path, "wb").write(data)
    except Exception:
        pass
    return data


def toplu_indir(istekler, max_age=3600 * 6, isci=12):
    """Birçok dosyayı PARALEL indirir. istekler = [(url, path), ...]

    Sıralı indirme 35 dosyada ~65 s sürüyordu; paralelde ~5 s.
    Eksik kalanlar sessizce atlanır (eski davranış korunur).
    """
    import concurrent.futures as _cf

    eksik = []
    for url, path in istekler:
        if not (os.path.exists(path) and (time.time() - os.path.getmtime(path)) < max_age):
            eksik.append((url, path))
    if not eksik:
        return 0
    ok = 0
    try:
        with _cf.ThreadPoolExecutor(max_workers=isci) as ex:
            futs = {ex.submit(_indir, u): p for u, p in eksik}
            for f in _cf.as_completed(futs):
                p = futs[f]
                try:
                    data = f.result()
                    open(p, "wb").write(data)
                    ok += 1
                except Exception:
                    pass
    except Exception:
        pass
    return ok


def _f(x):
    try:
        v = float(str(x).strip())
        return v
    except Exception:
        return None


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def season_codes():
    """İçinde bulunulan sezon + bir önceki. Temmuz'da otomatik döner."""
    import datetime as _dt
    now = _dt.date.today()
    # futbol sezonu Temmuz'da başlar: 2026-11 → 2627, 2026-05 → 2526
    start = now.year if now.month >= 7 else now.year - 1
    cur = f"{start % 100:02d}{(start + 1) % 100:02d}"
    prv = f"{(start - 1) % 100:02d}{start % 100:02d}"
    return [cur, prv]


def load_results(div, season, weight):
    path = os.path.join(CACHE, f"{div}_{season}.csv")
    try:
        raw = _get(f"{FD_URL}/mmz4281/{season}/{div}.csv", path)
    except Exception:
        return []
    out = []
    try:
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "ignore"))))
    except Exception:
        return out
    for r in rows:
        fthg, ftag = _f(r.get("FTHG")), _f(r.get("FTAG"))
        if fthg is None or ftag is None:
            continue
        hthg, htag = _f(r.get("HTHG")), _f(r.get("HTAG"))
        out.append(dict(
            div=div, date=(r.get("Date") or "").strip(),
            home=(r.get("HomeTeam") or "").strip(), away=(r.get("AwayTeam") or "").strip(),
            hg=fthg, ag=ftag, hthg=hthg, htag=htag, w=weight,
            hxg=_f(r.get("HxG")), axg=_f(r.get("AxG")),
            hs=_f(r.get("HS")), ash=_f(r.get("AS")),
            hst=_f(r.get("HST")), ast=_f(r.get("AST")),
            hc=_f(r.get("HC")), ac=_f(r.get("AC")),
            hy=_f(r.get("HY")), ay=_f(r.get("AY")),
            hr=_f(r.get("HR")), ar=_f(r.get("AR")),
            ref=(r.get("Referee") or "").strip(),
        ))
    return out


def load_season_row(div, season):
    path = os.path.join(CACHE, f"{div}_{season}.csv")
    try:
        raw = _get(f"{FD_URL}/mmz4281/{season}/{div}.csv", path)
        return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "ignore"))))
    except Exception:
        return []



# ---------------------------------------------------------------- saat / durum
#  ONEMLI: football-data fikstur saatleri UTC'dir. Kullaniciya her zaman
#  Turkiye Saati (UTC+3) gosterilir. Mac listesi yalnizca HENUZ BASLAMAMIS
#  maclardan olusur.
TZ_OFFSET = 3          # Turkiye UTC+3 (yil boyu sabit, DST yok)


def _parse_dt(date_dmy, time_hm):
    """'30/11/2026' + '18:00' (UTC) -> naive datetime (UTC)."""
    import datetime as _dt
    try:
        d, m, yy = [int(x) for x in str(date_dmy).strip().replace("-", "/").split("/")]
        hh, mi = [int(x) for x in str(time_hm or "00:00").strip().split(":")[:2]]
        return _dt.datetime(yy, m, d, hh, mi)
    except Exception:
        return None


def to_tr(date_dmy, time_hm):
    """UTC -> Turkiye Saati (UTC+3). (tarih, saat) dondurur."""
    import datetime as _dt
    dt = _parse_dt(date_dmy, time_hm)
    if not dt:
        return date_dmy, time_hm
    tr = dt + _dt.timedelta(hours=TZ_OFFSET)
    return f"{tr.day:02d}/{tr.month:02d}/{tr.year}", f"{tr.hour:02d}:{tr.minute:02d}"


def mac_durumu(date_dmy, time_hm, now=None):
    """
    Mac basladi mi?
      'ns'   = henuz baslamadi      (guivenli, onerilebilir)
      'live' = oynaniyor            (0-115 dk)
      'ft'   = bitmis                (115 dk sonrasi)
    Referans: mac saati UTC + 0 dk. Varsayilan mac suresi 115 dk
    (45+15+45+10 uzatma payi).
    """
    import datetime as _dt
    dt = _parse_dt(date_dmy, time_hm)
    if not dt:
        return "ns"
    now = now or _dt.datetime.utcnow()
    fark = (now - dt).total_seconds() / 60.0     # dakika
    if fark < 0:
        return "ns"
    if fark <= 115:
        return "live"
    return "ft"


def tr_simdi(now=None):
    """Su anki Turkiye saati (metin)."""
    import datetime as _dt
    now = now or _dt.datetime.utcnow()
    tr = now + _dt.timedelta(hours=TZ_OFFSET)
    return tr.strftime("%d/%m/%Y %H:%M")


def sadece_baslamamis(fixtures, now=None):
    """Yalnizca NOT STARTED maclari dondurur + TSİ saatlerini ekler."""
    out = []
    for f in fixtures or []:
        durum = mac_durumu(f.get("date"), f.get("time"), now=now)
        tr_d, tr_t = to_tr(f.get("date"), f.get("time"))
        g = dict(f)
        g["utc_date"], g["utc_time"] = f.get("date"), f.get("time")
        g["date"], g["time"] = tr_d, tr_t      # TSİ
        g["tsi"] = f"{tr_d} {tr_t}"
        g["durum"] = durum
        g["basladi"] = (durum != "ns")
        if durum == "ns":
            out.append(g)
    return out


def load_fixtures(force=False):
    path = os.path.join(CACHE, "fixtures.csv")
    if force and os.path.exists(path):
        try:
            os.remove(path)          # diski de tazele
        except Exception:
            pass
    raw = _get(f"{FD_URL}/fixtures.csv", path, max_age=900)
    rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig", "ignore"))))
    out = []
    for r in rows:
        if not r.get("HomeTeam"):
            continue
        out.append(dict(
            div=(r.get("Div") or "").strip(), league=DIVS.get((r.get("Div") or "").strip(), r.get("Div")),
            date=(r.get("Date") or "").strip(), time=(r.get("Time") or "").strip(),
            home=(r.get("HomeTeam") or "").strip(), away=(r.get("AwayTeam") or "").strip(),
            ref=(r.get("Referee") or "").strip(),
            oh=_f(r.get("AvgH")) or _f(r.get("B365H")), od=_f(r.get("AvgD")) or _f(r.get("B365D")),
            oa=_f(r.get("AvgA")) or _f(r.get("B365A")),
            o_over=_f(r.get("Avg>2.5")) or _f(r.get("B365>2.5")),
            o_under=_f(r.get("Avg<2.5")) or _f(r.get("B365<2.5")),
        ))
    return out




# ---------------------------------------------------------------- ESPN fikstür
# football-data yalnizca ~5 gun verir ve gelecek gunleri bos birakir.
# ESPN public API 7 gun ileriyi verir -> "her gun tum maclar" icin kullanilir.
_espn_fx_cache = {"t": 0, "list": None}


def espn_fixtures(gun_ileri=7, gun_geri=0, force=False, tarihler=None):
    """
    ESPN'den fikstur cekip football-data takim adlarina cevirir.

    tarihler: ['30/11/2026'] -> yalnizca o gun(ler) cekilir (gunluk tarama)
              None            -> gun_ileri/gun_geri araligi
    Donen kayitlar load_fixtures() ile ayni sekilde: div, league, date, time, home, away
    (date = UTC tarih, time = UTC saat — diger katmanlar TSİ'ye cevirir)
    """
    import time as _t
    try:
        import live
    except Exception:
        return []

    # gun bazli onbellek — her gun ayri anahtar
    anahtar = ("gunler", tuple(tarihler)) if tarihler else ("aralik", gun_ileri, gun_geri)
    _kayit = _espn_fx_cache.setdefault("gunler", {})
    if not force:
        hit = _kayit.get(anahtar)
        if hit and (_t.time() - hit[1]) < 900:
            return hit[0]

    import datetime as _dt
    data = build_data()
    gbd = data["games_by_div"]
    fd_teams = {}
    for div, games in gbd.items():
        ss = set()
        for g in games[-450:]:
            ss.add(g["home"]); ss.add(g["away"])
        fd_teams[div] = ss

    def resolve(name, div):
        for t in (fd_teams.get(div) or ()):
            if live.isim_eslesir(name, t):
                return t
        return None

    if tarihler:
        # TARIH PENCERESI (tur 35): TSİ 00:00-06:00 arasi baslayan maclar
        # (Guney Amerika: Boca, The Strongest, Colon...) UTC'de ONCEKI gune
        # duser. Sadece istenen gunu sormak bu maclari tamamen kaybediyordu.
        gunler = []
        for dmy in tarihler:
            try:
                d = _dt.datetime.strptime(dmy, "%d/%m/%Y").date()
            except Exception:
                gunler.append(dmy)
                continue
            onceki = d - _dt.timedelta(days=1)
            gunler.append(f"{onceki.day:02d}/{onceki.month:02d}/{onceki.year}")
            gunler.append(dmy)
        # tekrarlari at
        gorulen, _g2 = set(), []
        for g in gunler:
            if g not in gorulen:
                gorulen.add(g); _g2.append(g)
        gunler = _g2
        tarihler_dolu = True
    else:
        today = _dt.date.today()
        gunler = []
        for off in range(-abs(gun_geri), gun_ileri + 1):
            d = today + _dt.timedelta(days=off)
            gunler.append(f"{d.day:02d}/{d.month:02d}/{d.year}")

    # --- PARALEL cekim: 51 lig sirayla 75 s suruyordu, paralelde ~5 s
    import concurrent.futures as _cf
    _isler = [(dmy, div, slug) for dmy in gunler for div, slug in live.ESPN_SLUG.items()]
    _sonuc = {}

    def _cek(is_):
        dmy_, div_, slug_ = is_
        try:
            return (dmy_, div_, live.scoreboard(slug_, dmy_) or [])
        except Exception:
            return (dmy_, div_, [])

    try:
        with _cf.ThreadPoolExecutor(max_workers=16) as ex:
            for dmy_, div_, evs_ in ex.map(_cek, _isler):
                _sonuc[(dmy_, div_)] = evs_
    except Exception:
        _sonuc = {}

    out, seen = [], set()
    for dmy in gunler:
        for div, slug in live.ESPN_SLUG.items():
            evs = _sonuc.get((dmy, div), [])
            for ev in evs:
                if ev.get("state") != "pre":
                    continue                       # sadece baslamamis
                h = resolve(ev["home"], div)
                a = resolve(ev["away"], div)
                if not (h and a):
                    # SADECE-ESPN liglerinde: isim cozulemese de gecir (istatistik yok)
                    if div in SPORTOTO_DIVS:
                        h = h or (ev.get("home") or "").strip()
                        a = a or (ev.get("away") or "").strip()
                        if not (h and a):
                            continue
                    else:
                        continue                   # 17 cekirdek ligde: ikisi de taninmali
                key = (div, norm(h), norm(a), ev["date"])
                if key in seen:
                    continue
                seen.add(key)
                # ESPN date: '2026-11-30' + saat ISO
                iso = (ev.get("date") or "") + "T" + "00:00"
                dd, tt = _iso_to_utc(ev)
                out.append(dict(
                    div=div, league=DIVS.get(div, div),
                    date=dd, time=tt,
                    home=h, away=a, ref="",
                    oh=None, od=None, oa=None,
                    o_over=None, o_under=None,
                    kaynak="espn",
                    espn_id=ev.get("id"),
                    espn_slug=slug,
                    espn_home=ev.get("home"), espn_away=ev.get("away"),
                ))
    _kayit[anahtar] = (out, _t.time())
    return out


def _iso_to_utc(ev):
    """ESPN ev -> (dd/mm/yyyy, HH:MM) UTC."""
    import datetime as _dt
    raw = ev.get("_raw_date")
    if not raw:
        raw = ev.get("date") or ""
    try:
        s = raw.replace("Z", "")
        if len(s) <= 10:
            dt = _dt.datetime.strptime(s, "%Y-%m-%d")
        else:
            dt = _dt.datetime.fromisoformat(s)
        return f"{dt.day:02d}/{dt.month:02d}/{dt.year}", f"{dt.hour:02d}:{dt.minute:02d}"
    except Exception:
        d = (ev.get("date") or "")[:10].split("-")
        if len(d) == 3:
            return f"{d[2]}/{d[1]}/{d[0]}", "00:00"
        return ev.get("date") or "", "00:00"


# ---------------------------------------------------------------- Mackolik
# ESPN'in TUM lig katalogu (sports.core.api.espn.com, 220 lig) Turkiye'den
# yalnizca `tur.1` iceriyor. Ziraat Turkiye Kupasi ESPN'de HIC YOK; dunya
# listesinde de gorunmuyor. Ayni sekilde Ozbekistan, Myanmar, bazi Afrika
# ligleri ESPN kapsami disinda. Bunlar Mackolik'ten alinir.
#
# Eslesme anahtari: (ulke, turnuva) -> bizim div kodumuz.
# Bir turnuva burada yoksa div="MKMIS" olur ve yalnizca LISTEDE gorunur
# (analiz edilmez) — uydurma tahmin uretmemek icin.
MK_DIV = {
    ("Türkiye", "Ziraat Türkiye Kupası"): "ZTK",
    ("Özbekistan", "Süper Lig"): "UZB1",
    ("İran", "Pers Körfez Pro Ligi"): "IRN1",
    ("Bulgaristan", "1. Lig"): "BUL1",
    ("Hırvatistan", "1. HNL"): "CRO1",
    ("Slovenya", "1. SNL"): "SVN1",
    ("Macaristan", "NB I"): "HUN1",
    ("Arnavutluk", "Süper Lig"): "ALB1",
    ("G. Kıbrıs Rum Kesimi", "1. Lig"): "CYP1",
    ("BAE", "Körfez Ligi"): "UAE1",
    ("Katar", "Yıldızlar Ligi"): "QAT1",
    ("Irak", "Irak Ligi"): "IRQ1",
    ("Kuveyt", "1. Lig"): "KUW1",
    ("Ürdün", "Pro Lig"): "JOR1",
    ("Lübnan", "Premier Lig"): "LBN1",
    ("Umman", "Profesyonel Lig"): "OMN1",
    ("Bahreyn", "Premier Lig"): "BHR1",
    ("Polonya", "Kupa"): "POLC",
    ("Uganda", "Premier Lig"): "UGA1",
    ("Zambiya", "Süper Lig"): "ZAM1",
    ("Kamerun", "Elit Ligi 1"): "CMR1",
    ("Myanmar", "Ulusal Lig"): "MYA1",
    ("İsrail", "A Ligi"): "ISR2",
    ("Romanya", "Kupa"): "ROUC",
    ("Danimarka", "Kupa"): "DENC",
    ("İsviçre", "Kupa"): "SUIC",
    ("İsrail", "Ligat ha'Al"): "ISR1",
    ("Danimarka", "DBU Kupası"): "DENC",
    ("Bolivya", "Premier Lig"): "BOL1",
    ("İsveç", "Allsvenskan - Play-out"): "SWE1",
    ("Avusturya", "WFV Kupası"): "AUT1",
}

# GURULTU SUZGECI (tur 35): Mackolik cok genis — genclik, kadin, amator ve
# rezerv ligleri de listeliyor. Bunlar icin gecmis istatistik YOK, model
# kuramayiz; listeye koymak sadece kalabalik yapar. Disarida birakilir.
_MK_GURULTU = re.compile(
    r"U1[5-9]\b|U2[0-3]\b|\(K\)|Kadın|Kadin|Amatör|Amator|Rez\.|Reserve|"
    r"Rezerv|Gençlik|Genclik|Mladinska|Youth|Akademi",
    re.I)


def mk_gurultu_mu(lig_adi):
    """Genc/kadin/amator/rezerv ligi mi? (analiz edilemez -> listeye girmez)"""
    return bool(_MK_GURULTU.search(lig_adi or ""))


def mk_div_bul(lig_adi):
    """'Turkiye · Ziraat Turkiye Kupasi' -> 'ZTK'. Bilinmeyen -> 'MKMIS'."""
    if not lig_adi:
        return "MKMIS"
    if " · " in lig_adi:
        ulke, turnuva = lig_adi.split(" · ", 1)
    else:
        ulke, turnuva = "", lig_adi
    return MK_DIV.get((ulke.strip(), turnuva.strip()), "MKMIS")


def mackolik_fikstur(tarihler=None, durum="pre"):
    """Mackolik maclarini fikstur bicimine cevir.

    Donen kayitlar load_fixtures() ile ayni: div, league, date, time,
    home, away (+ kaynak='mackolik').
    """
    try:
        import mackolik
    except Exception:
        return []
    out = []
    gunler = tarihler or [None]
    for dmy in gunler:
        mk_tarih = None
        if dmy:
            try:
                d = _dt0.datetime.strptime(dmy, "%d/%m/%Y")
                mk_tarih = d.strftime("%Y-%m-%d")
            except Exception:
                mk_tarih = None
        for m in mackolik.maclar(mk_tarih):
            if durum and m.get("state") != durum:
                continue
            lig = m.get("lig") or m.get("lig_not") or ""
            if mk_gurultu_mu(lig):
                continue
            div = mk_div_bul(lig)
            # ONEMLI: Mackolik saati TSİ verir, ESPN UTC verir. Tum boru hatti
            # UTC bekledigi icin burada 3 saat geri aliyoruz. Aksi hâlde
            # ayni mac iki kez listede gorunur (tekrar yakalanmaz).
            try:
                hh, mm = (m.get("time") or "0:0").split(":")
                d0 = _dt0.datetime.strptime(m.get("date") or "", "%d/%m/%Y")
                u = d0.replace(hour=int(hh), minute=int(mm)) - _dt0.timedelta(hours=3)
                utc_date = f"{u.day:02d}/{u.month:02d}/{u.year}"
                utc_time = f"{u.hour:02d}:{u.minute:02d}"
            except Exception:
                utc_date, utc_time = m.get("date") or "", m.get("time") or ""
            out.append(dict(
                div=div,
                league=DIVS.get(div, lig or "Mackolik"),
                date=utc_date,
                time=utc_time,
                home=m.get("home") or "",
                away=m.get("away") or "",
                ref="",
                oh=None, od=None, oa=None, o_over=None, o_under=None,
                kaynak="mackolik",
                mk_lig=lig,
                mk_id=m.get("id"),
            ))
    return out


# DIKKAT: 'united' burada YOK — Sheffield United ile Sheffield Wednesday'yi
# ayirmak icin kimlik kelimesi olarak kalmali. 'utd' -> 'united' cevrilir.
_MK_SUFIX = {"fc", "fa", "sc", "cf", "acf", "afc", "sk", "if", "bk",
             "cs", "club", "fk", "cd", "ca", "calcio"}
# "kimlik" kelimeleri: iki tarafta da farkliysa mac AYNI DEGIL
# (Manchester United vs Manchester City tuzagi)
_MK_KIMLIK = {"united", "city", "town", "rovers", "wanderers", "albion",
              "athletic", "county", "hotspur", "olympic", "dynamo",
              "lokomotiv", "cska", "real", "sporting", "atletico",
              "hapoel", "maccabi", "beitar", "bnei", "ironi",
              "wednesday", "thursday", "north", "south", "east", "west",
              "central", "junior", "reserve", "academy"}


_MK_KISALTMA = {
    "utd": "united", "hb": "hapoel beersheva", "h": "hapoel", "m": "maccabi",
    "bj": "bnei yehuda", "b": "beitar", "ih": "ironi",
    "dep": "deportivo", "dep.": "deportivo", "atl": "atletico",
    "atletico": "atletico", "sp": "sporting", "sd": "sporting",
    "sanch": "sanchinarro", "fuen": "fuenlabrada",
}


_MK_YAS = re.compile(r"\b[uU]\s?-?\s?([12]\d)\b")


def _mk_yas(x):
    """'Al Hilal U21' -> '21'. Yas takimlarini ayirt etmek icin."""
    m = _MK_YAS.search(str(x or ""))
    return m.group(1) if m else ""


def _mk_kelime(x):
    """Takim adini kelime kumesine cevir (klup eklerini at).

    DIKKAT: engine.norm() bosluklari da siler -> kelime ayrisi kaybolur.
    Bu yuzden burada ayri bir normalizasyon kullanilir.
    """
    s = unicodedata.normalize("NFKD", str(x or "")).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", " ", s.lower())
    kel = []
    for w in s.split():
        if not w or w in _MK_SUFIX:
            continue
        kel.append(_MK_KISALTMA.get(w, w))
    return set(kel)


def _ayni_mac_mi(a, b):
    """Iki fikstur kaydi ayni maci mi? (ESPN vs Mackolik tekrari)

    Mackolik ve ESPN ayni takimi farkli yazar:
        ESPN 'FC Emmen'      Mackolik 'Emmen'
        ESPN 'Al Taawoun'    Mackolik 'Al Taawon'
        ESPN 'Kuching City'  Mackolik 'Kuching FA'
    Ama 'Manchester United' ile 'Manchester City' AYRI takimlar.
    Kural: kelime kumesi + kimlik kelimesi + yas takimi + saat yakınligi.
    """
    import difflib

    def benzer(x, y):
        # yas takimi farki: 'Al Hilal' ile 'Al Hilal U21' ayni takim DEGIL
        if _mk_yas(x) != _mk_yas(y):
            return False
        ax, by = _mk_kelime(x), _mk_kelime(y)
        if not ax or not by:
            return False
        if not (ax & by):
            return False
        # 1) kimlik kelimeleri: ikisinde de varsa AMA farkliysa -> ayri takim
        #    (Sheffield United vs Sheffield Wednesday, Man Utd vs Man City)
        kx, ky = ax & _MK_KIMLIK, by & _MK_KIMLIK
        if kx and ky and not (kx & ky):
            return False
        # 2) cekirdek kelimeler: ikisinde de varsa kesisim ARANIR
        #    (Manchester United vs Newcastle United -> manchester/newcastle)
        cx = ax - _MK_KIMLIK
        cy = by - _MK_KIMLIK
        # DIKKAT: Mackolik 'Shanghai Shenhua' -> 'S. Shenhua' yazar. Mackolik
        # kumesinde tek harflik parca = sehir kisaltmasidir; cekirdek kontrolunden
        # cikarilir. Tek harf gercek bir kelime olamaz.
        cx = {w for w in cx if len(w) > 1} or cx
        cy = {w for w in cy if len(w) > 1} or cy
        if cx and cy and not (cx & cy):
            return False
        # 3) yazim varyanti: 'Al Taawoun' vs 'Al Taawon'
        fx = re.sub(r"[^a-z]", "", "".join(sorted(cx - cy)))
        fy = re.sub(r"[^a-z]", "", "".join(sorted(cy - cx)))
        if not fx or not fy:
            return True                              # tam kapsama
        if fx[:3] == fy[:3] and abs(len(fx) - len(fy)) <= 3:
            return True                              # ayni kok, yazim farki
        if len(fx) <= 4 or len(fy) <= 4:
            return True                              # kisaltma (BB, HB)
        return difflib.SequenceMatcher(None, fx, fy).ratio() >= 0.60

    duz = benzer(a.get("home"), b.get("home")) and benzer(a.get("away"), b.get("away"))
    cap = benzer(a.get("home"), b.get("away")) and benzer(a.get("away"), b.get("home"))
    if not (duz or cap):
        return False                 # takimlar tutmuyorsa saat konusmanin anlami yok
    # Saat kontrolu: iki takim da eslesti. Simdi saat farki.
    #   - Ayni kaynak grubu (ESPN vs ESPN) -> 90 dk tolerans
    #   - Karisik kaynak (ESPN vs Mackolik) -> 4 saate kadar tolerans
    #     Cunku ESPN UTC, Mackolik TSİ verir: ayni mac 3 saat farkli gorunur.
    #     Takimlar birebir eslestigi icin bu guvenli. Boylece ayni mac iki
    #     kez listelenmez.
    kay_a = (a.get("kaynak") or "").lower()
    kay_b = (b.get("kaynak") or "").lower()
    karisik = bool(kay_a and kay_b and kay_a != kay_b)
    tolerans = 240 if karisik else 90
    # DIKKAT: canli ESPN kayitlarinda 'time' alani HIC YOK (yalnizca clock
    # = "42'" var). Saat karsilastirmasi yapilamazsa saat kontrolu atlanir —
    # iki takim da eslestiği icin bu yeterince guvenli.
    ta = (a.get("time") or "").strip()
    tb = (b.get("time") or "").strip()
    if ":" not in ta or ":" not in tb:
        return True
    try:
        h1, m1 = ta.split(":")[:2]
        h2, m2 = tb.split(":")[:2]
        if abs((int(h1) * 60 + int(m1)) - (int(h2) * 60 + int(m2))) > tolerans:
            return False
    except Exception:
        pass
    return True


def tum_fikstur(gun_ileri=7, force=False, tarihler=None):
    """
    Birlesik fikstur: football-data + ESPN (tekrarlar ayiklanir).

    GUNLUK TARAMA: `tarihler` verilirse ESPN yalnizca o gun(ler) icin cagrilir.
    Boylece tek gunluk tarama 17 lig istegi kadar kalir (136 degil).

    tarihler: ['30/11/2026'] gibi liste. None -> tum gunler.
    """
    out = []
    seen = set()

    def ekle(f):
        k = (f.get("div"), norm(f.get("home")), norm(f.get("away")),
             (f.get("date") or "")[:10])
        if k in seen:
            return
        seen.add(k)
        out.append(f)

    for f in load_fixtures(force=force):
        ekle(f)

    if tarihler:
        # sadece istenen gunler -> gunluk ESPN cagrisi
        for dmy in tarihler:
            for f in espn_fixtures(tarihler=[dmy], force=force):
                ekle(f)
    else:
        for f in espn_fixtures(gun_ileri=gun_ileri, force=force):
            ekle(f)

    # ---- MACKOLIK KATMANI (tur 35) --------------------------------
    # ESPN'de HIC olmayan turnuvalar (Ziraat Turkiye Kupasi, Ozbekistan,
    # Myanmar, bazi Asya/Afrika ligleri) Mackolik'ten eklenir.
    # Tekrar korumasi: ayni takimlar + yakin saat -> ESPN kaydi kazanir.
    try:
        mevcut_mac = list(out)
        for f in mackolik_fikstur(tarihler=tarihler, durum="pre"):
            if any(_ayni_mac_mi(f, e) for e in mevcut_mac):
                continue
            ekle(f)
    except Exception as e:
        print("[fikstur] mackolik hata:", e, flush=True)

    # ---- TSİ GUN SUZGECI (tur 35) -------------------------------------
    # ESPN UTC gunune gore listeler. Istenen gun "TSİ gunu"dur: TSİ 00:00-
    # 06:00 arasi baslayan maclar UTC'de onceki gune duser (Guney Amerika,
    # MLS, Meksika). Bu yuzden onceki UTC gunu de cekiyoruz ve burada TSİ
    # tarihine gore suzuyoruz. Boylece "3 Aralik TSİ" = 3 Aralik gunu
    # Turkiye'de oynanan TUM maclar.
    if tarihler:
        istenen = set()
        for dmy in tarihler:
            if isinstance(dmy, str) and "/" in dmy:
                istenen.add(dmy)
        if istenen:
            suzulmus = []
            for f in out:
                tr_d, _tr_t = to_tr(f.get("date"), f.get("time"))
                if tr_d in istenen or not tr_d:
                    suzulmus.append(f)
            out = suzulmus
    return out


# ---------------------------------------------------------------- istatistik

def _ad_esle(games, name):
    """Mac havuzunda takimi bul: tam -> alt-dize -> alias (live.isim_eslesir).

    Kupa macinda 'VfB Stuttgart' gelir, lig verisinde 'Stuttgart' yazar.
    Donen: havuzdaki gercek ad (yoksa None).
    """
    n = norm(name)
    adlar = set()
    for g in games:
        adlar.add(g["home"]); adlar.add(g["away"])
    # 1) tam eslesme
    for t in adlar:
        if norm(t) == n:
            return t
    # 2) alt-dize (en az 4 karakter)
    if len(n) >= 4:
        for t in sorted(adlar, key=len):
            tn = norm(t)
            if len(tn) >= 4 and (tn in n or n in tn):
                return t
    # 3) alias tablosu
    try:
        import live as _lv
        for t in adlar:
            if _lv.isim_eslesir(name, t):
                return t
    except Exception:
        pass
    return None


def team_stats(games, name):
    """Bir takımın ev/deplasman ayrık ağırlıklı istatistikleri."""
    _gercek = _ad_esle(games, name)
    if _gercek:
        name = _gercek
    n = norm(name)
    st = {"home": defaultdict(float), "away": defaultdict(float), "n": defaultdict(int)}
    for g in games:
        is_home = norm(g["home"]) == n
        is_away = norm(g["away"]) == n
        if not (is_home or is_away):
            continue
        gf = g["hg"] if is_home else g["ag"]
        ga = g["ag"] if is_home else g["hg"]
        side = "home" if is_home else "away"
        w = g["w"]
        st[side]["gf"] += gf * w
        st[side]["ga"] += ga * w
        st[side]["n"] += w
        st["n"][side] += 1
        st[side]["pts"] += (3 if gf > ga else 1 if gf == ga else 0) * w
        st[side]["wins"] += (1 if gf > ga else 0) * w
        st[side]["draws"] += (1 if gf == ga else 0) * w
        st[side]["losses"] += (1 if gf < ga else 0) * w
        st[side]["btts"] += (1 if gf > 0 and ga > 0 else 0) * w
        st[side]["over25"] += (1 if gf + ga > 2.5 else 0) * w
        st[side]["cs"] += (1 if ga == 0 else 0) * w
        st[side]["fts"] += (1 if gf == 0 else 0) * w
        for k, hk, ak in (("xg", "hxg", "axg"), ("shots", "hs", "ash"), ("sot", "hst", "ast"),
                          ("corners", "hc", "ac"), ("yellows", "hy", "ay"), ("reds", "hr", "ar")):
            hv, av = g[hk], g[ak]
            if hv is None or av is None:
                continue
            st[side][k] += (hv if is_home else av) * w
            st[side][k + "_ag"] += (av if is_home else hv) * w
            st[side][k + "_n"] += w
        if g["hthg"] is not None and g["htag"] is not None:
            htf = g["hthg"] if is_home else g["htag"]
            st[side]["ht_gf"] += htf * w
            st[side]["ht_n"] += w
    return st


def per(st, side, key):
    d = st[side]
    if key in ("corners", "yellows", "reds", "xg", "shots", "sot"):
        n = d.get(key + "_n", 0)
        return (d[key] / n) if n else None
    if key == "corners_ag":
        n = d.get("corners_n", 0)
        return (d["corners_ag"] / n) if n else None
    n = d.get("n", 0)
    return (d[key] / n) if n else None


def league_baseline(games):
    """Lig ortalamaları: ev sahibi/deplasman gol, korner, kart, xG, ilk yarı payı."""
    acc = defaultdict(float)
    cnt = 0
    for g in games:
        w = g["w"]
        acc["hg"] += g["hg"] * w
        acc["ag"] += g["ag"] * w
        acc["tot"] += (g["hg"] + g["ag"]) * w
        if g["hthg"] is not None and g["htag"] is not None:
            acc["ht"] += (g["hthg"] + g["htag"]) * w
            acc["ht_n"] += w
        if g["hc"] is not None and g["ac"] is not None:
            acc["hc"] += g["hc"] * w
            acc["ac"] += g["ac"] * w
            acc["cor_n"] += w
        if g["hy"] is not None and g["ay"] is not None:
            acc["hy"] += g["hy"] * w
            acc["ay"] += g["ay"] * w
            acc["card_n"] += w
        if g["hxg"] is not None and g["axg"] is not None:
            acc["hxg"] += g["hxg"] * w
            acc["axg"] += g["axg"] * w
            acc["xg_n"] += w
        acc["btts"] += (1 if g["hg"] > 0 and g["ag"] > 0 else 0) * w
        acc["over25"] += (1 if g["hg"] + g["ag"] > 2.5 else 0) * w
        cnt += w
    if not cnt:
        return None
    return dict(
        n=cnt, hg=acc["hg"] / cnt, ag=acc["ag"] / cnt, tot=acc["tot"] / cnt,
        ht_share=(acc["ht"] / acc["ht_n"] / (acc["tot"] / cnt)) if acc["ht_n"] and acc["tot"] else 0.45,
        hc=(acc["hc"] / acc["cor_n"]) if acc["cor_n"] else 5.3,
        ac=(acc["ac"] / acc["cor_n"]) if acc["cor_n"] else 4.6,
        hy=(acc["hy"] / acc["card_n"]) if acc["card_n"] else 1.9,
        ay=(acc["ay"] / acc["card_n"]) if acc["card_n"] else 2.1,
        hxg=(acc["hxg"] / acc["xg_n"]) if acc["xg_n"] else 1.45,
        axg=(acc["axg"] / acc["xg_n"]) if acc["xg_n"] else 1.20,
        btts=acc["btts"] / cnt, over25=acc["over25"] / cnt,
    )


# ---------------------------------------------------------------- Poisson

def pois(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def dc_tau(i, j, lam, mu, rho=-0.06):
    if i == 0 and j == 0:
        return 1 - lam * mu * rho
    if i == 0 and j == 1:
        return 1 + lam * rho
    if i == 1 and j == 0:
        return 1 + mu * rho
    if i == 1 and j == 1:
        return 1 - rho
    return 1.0


def score_grid(lh, la, rho=-0.06, maxg=9):
    grid = {}
    tot = 0
    for i in range(maxg + 1):
        for j in range(maxg + 1):
            p = pois(i, lh) * pois(j, la) * dc_tau(i, j, lh, la, rho)
            p = max(p, 0)
            grid[(i, j)] = p
            tot += p
    for k in grid:
        grid[k] /= tot
    return grid


def market_probs(grid):
    p1 = sum(p for (i, j), p in grid.items() if i > j)
    px = sum(p for (i, j), p in grid.items() if i == j)
    p2 = sum(p for (i, j), p in grid.items() if i < j)
    ov = lambda line: sum(p for (i, j), p in grid.items() if i + j > line)
    btts = sum(p for (i, j), p in grid.items() if i > 0 and j > 0)
    top = sorted(grid.items(), key=lambda kv: -kv[1])[:5]
    return dict(
        p1=p1, px=px, p2=p2, btts=btts,
        over15=ov(1.5), over25=ov(2.5), over35=ov(3.5), over45=ov(4.5),
        under25=1 - ov(2.5), under35=1 - ov(3.5),
        scores=[{"score": f"{i}-{j}", "prob": round(p * 100, 1)} for (i, j), p in top],
    )


def total_line_probs(lam, line, dist="poisson"):
    """Toplam korner/kart için üst-alt olasılığı."""
    if lam is None or lam <= 0:
        return None
    # aşırı dağılım (overdispersion) düzeltmesi: negatif binom yaklaşımı
    over = 1 - sum(pois(k, lam) for k in range(0, int(line) + 1))
    over = min(max(over, 0.01), 0.99)
    # Poisson korner için fazla keskin; hafifçe ortalamaya çek
    over = 0.85 * over + 0.15 * 0.5
    return dict(over=over, under=1 - over, lambda_=lam)


def shrink(value, prior, n, k=5.0):
    if value is None:
        return prior
    return (value * n + prior * k) / (n + k)


def implied(odds_list):
    """Marjı temizlenmiş piyasa olasılıkları (proportional)."""
    if not odds_list or any((o is None or o <= 1.01) for o in odds_list):
        return None
    raw = [1.0 / o for o in odds_list]
    s = sum(raw)
    return [r / s for r in raw]


# ---------------------------------------------------------------- ana analiz

# ============================================================ KORNER MOTORU v2
# Brosur modeli: son 5 / son 10 / sezon AYRI, ic-dis saha AYRI, H2H dahil,
# ampirik ust orani %60 + Poisson %40, sakatlik carpani, guven skoru.
# Yalnizca UST. Alt uretilmez.

KORNER_HATLAR = (8.5, 9.5, 10.5, 11.5)
_HAT_KEY = {8.5: "u85", 9.5: "u95", 10.5: "u105", 11.5: "u115"}


def _tarih_key(d):
    """dd/mm/yyyy veya dd/mm/yy -> (y,m,d). String siralamasi YANLIS sonuc verir."""
    try:
        q = str(d or "").replace("-", "/").split("/")
        dd, mm, yy = int(q[0]), int(q[1]), int(q[2])
        if yy < 100:
            yy += 2000
        return (yy, mm, dd)
    except Exception:
        return (0, 0, 0)


def _oran(liste, esik):
    """Kac macta toplam korner esigi gecti -> yuzde."""
    if not liste:
        return None
    return sum(1 for x in liste if x > esik) / len(liste) * 100.0


def _corner_paket(maclar, takim, limit=None):
    """Bir takimin mac listesinden korner ozeti (kazanilan/verilen/toplam)."""
    L = maclar[:limit] if limit else maclar
    if not L:
        return None
    kazan, verd, tot = [], [], []
    for m in L:
        if norm(m["home"]) == norm(takim):
            kazan.append(m["hc"]); verd.append(m["ac"])
        else:
            kazan.append(m["ac"]); verd.append(m["hc"])
        tot.append(m["hc"] + m["ac"])
    n = len(L)
    return dict(n=n,
                kazan=round(sum(kazan) / n, 2),
                verd=round(sum(verd) / n, 2),
                tot=round(sum(tot) / n, 2),
                u85=round(_oran(tot, 8.5) or 0, 1),
                u95=round(_oran(tot, 9.5) or 0, 1),
                u105=round(_oran(tot, 10.5) or 0, 1),
                u115=round(_oran(tot, 11.5) or 0, 1),
                liste=tot)


def korner_veri(data, div, takim, sezon="2627", onceki="2526"):
    """Takimin korner gecmisi: son5 / son10 / sezon / ic saha / dis saha."""
    guncel = data["games_by_div"].get(div) or []
    # agirligi 1.0 olanlar guncel sezon; 0.35 olanlar onceki sezon
    s = [m for m in guncel if m.get("w", 1.0) >= 0.9 and
         (norm(m["home"]) == norm(takim) or norm(m["away"]) == norm(takim))]
    o = [m for m in guncel if m.get("w", 1.0) < 0.9 and
         (norm(m["home"]) == norm(takim) or norm(m["away"]) == norm(takim))]
    s.sort(key=lambda m: _tarih_key(m.get("date")), reverse=True)
    o.sort(key=lambda m: _tarih_key(m.get("date")), reverse=True)
    hepsi = s + o
    return dict(
        son5=_corner_paket(hepsi, takim, 5),
        son10=_corner_paket(hepsi, takim, 10),
        sezon=_corner_paket(s, takim),
        ev=_corner_paket([m for m in s if norm(m["home"]) == norm(takim)], takim),
        dep=_corner_paket([m for m in s if norm(m["away"]) == norm(takim)], takim),
    )


def korner_h2h(data, div, ev, dep):
    """Iki takim arasindaki gecmis karsilasmala (korner)."""
    g = data["games_by_div"].get(div) or []
    a, b = norm(ev), norm(dep)
    ms = [m for m in g if {norm(m["home"]), norm(m["away"])} == {a, b}]
    ms.sort(key=lambda m: _tarih_key(m.get("date")), reverse=True)
    return [m["hc"] + m["ac"] for m in ms[:8]]


def _p_ust(lam, cizgi):
    k = int(math.floor(cizgi))
    p_le = sum(pois(i, lam) for i in range(k + 1))
    return max(0.0, min(100.0, (1 - p_le) * 100))


def korner_model(fx, data, sakat_carpan=1.0):
    """Bir mac icin tam korner analizi. Dongu yok, saf hesap."""
    div, ev, dep = fx["div"], fx["home"], fx["away"]
    if not (data["games_by_div"].get(div)):
        return None
    E = korner_veri(data, div, ev)
    D = korner_veri(data, div, dep)
    if not E["sezon"] or not D["sezon"]:
        return None

    e_ev = E["ev"] or E["sezon"]
    d_dep = D["dep"] or D["sezon"]
    # A) iki takimin URETTIGI korner (ic/dis saha)
    uret = e_ev["kazan"] + d_dep["kazan"]
    # B) iki takimin RAKIBE VERDIGI korner (ic/dis saha)
    verilen = e_ev["verd"] + d_dep["verd"]
    lam_saha = (uret + verilen) / 2.0
    # C) sezon toplam ortalamalari (capraz kontrol)
    lam_sezon = (E["sezon"]["tot"] + D["sezon"]["tot"]) / 2.0
    # D) son 10 toplam ortalamasi (capraz kontrol)
    lam_s10 = ((E["son10"] or E["sezon"])["tot"] + (D["son10"] or D["sezon"])["tot"]) / 2.0

    lam = 0.5 * lam_saha + 0.25 * lam_sezon + 0.25 * lam_s10
    lam_ham = lam
    lam *= max(0.75, min(1.25, sakat_carpan))     # sakatlik duzeltmesi

    # ampirik: iki takimin son 10 macinda ust gerceklesme orani
    amp = {}
    for c in KORNER_HATLAR:
        k = _HAT_KEY[c]
        e10 = (E["son10"] or E["sezon"]).get(k) or 0
        d10 = (D["son10"] or D["sezon"]).get(k) or 0
        amp[c] = (e10 + d10) / 2.0
    po = {c: _p_ust(lam, c) for c in KORNER_HATLAR}
    son = {c: round(0.6 * amp[c] + 0.4 * po[c], 1) for c in KORNER_HATLAR}

    hh = korner_h2h(data, div, ev, dep)

    # --- guven skoru (0-100)
    puan = 0.0
    puan += max(0.0, min(40.0, (son[8.5] - 50) * 40 / 40))       # olasilik
    yon = [lam_saha, lam_sezon, lam_s10]
    mn, mx = min(yon), max(yon)
    yay = (mx - mn) / mn if mn else 1.0
    puan += max(0.0, 30.0 * (1 - min(1.0, yay / 0.25)))          # tutarlilik
    n_ornek = min(E["sezon"]["n"], D["sezon"]["n"])
    puan += min(15.0, 15.0 * n_ornek / 15.0)                     # orneklem
    if hh:
        puan += 10.0 * sum(1 for x in hh if x > 8.5) / len(hh)   # H2H
    else:
        puan += 5.0
    puan += max(0.0, min(10.0, 10.0 + (sakat_carpan - 1.0) * 100))
    guven = round(puan, 1)

    # --- en guclu UST cizgisi: 9.5 once (daha iyi oran), destek varsa
    secim, olas = None, son[8.5]
    for c in (9.5, 8.5, 10.5):
        if son[c] >= 62.0:
            secim, olas = c, son[c]
            break

    aralik = None
    if lam:
        aralik = "%d – %d" % (max(1, int(round(lam - 1.6))), int(round(lam + 1.9)))

    return dict(
        hatlar={str(c): son[c] for c in KORNER_HATLAR},
        ampirik={str(c): round(amp[c], 1) for c in KORNER_HATLAR},
        poisson={str(c): round(po[c], 1) for c in KORNER_HATLAR},
        lam=round(lam, 2), lam_ham=round(lam_ham, 2),
        lam_saha=round(lam_saha, 2), lam_sezon=round(lam_sezon, 2), lam_s10=round(lam_s10, 2),
        h2h=hh,
        guven=guven,
        karar=dict(cizgi=secim, olasilik=olas if secim else None,
                   gec=(secim is None)),
        aralik=aralik,
        ev=dict(son5=E["son5"], son10=E["son10"], sezon=E["sezon"], ev=E["ev"]),
        dep=dict(son5=D["son5"], son10=D["son10"], sezon=D["sezon"], dep=D["dep"]),
        sakat_carpan=sakat_carpan,
    )



def _korner_v2_cikti(km):
    """korner_model ciktisini API/UI icin sade sozluge cevir."""
    if not km:
        return None
    ev, dep = km["ev"], km["dep"]
    return dict(
        hatlar=km["hatlar"], guven=km["guven"], karar=km["karar"],
        lam=km["lam"], aralik=km["aralik"], h2h=km["h2h"],
        ampirik=km["ampirik"], poisson=km["poisson"],
        sakat_carpan=km.get("sakat_carpan"),
        lin=dict(
            ev=dict(son5=ev.get("son5"), son10=ev.get("son10"),
                    sezon=ev.get("sezon"), saha=ev.get("ev")),
            dep=dict(son5=dep.get("son5"), son10=dep.get("son10"),
                     sezon=dep.get("sezon"), saha=dep.get("dep")),
        ),
    )


def _havuz_sec(div, data):
    """Macin div'i icin (oyun havuzu, baz oranlar) dondur.

    Kupa maci (ESPC/ITAC/...) ise ilgili ulkenin ligleri birlestirilir;
    boylece kupa takimlari ana lig verisinden analiz edilebilir.
    """
    gbd = data["games_by_div"]
    bbd = data["base_by_div"]

    # ONEMLI: yalnizca KUPA maclari birlestirilir. Cekirdek ligler (E0, SP1,
    # I1, D1, F1...) KENDI havuzunda kalir — aksi hâlde baz oranlar kirlenir
    # ve tum lig tahminleri bozulur.
    kaynaklar = KUPA_KAYNAK.get(div) or (div,)
    kaynaklar = [k for k in kaynaklar if gbd.get(k)]

    if len(kaynaklar) <= 1:
        k = kaynaklar[0] if kaynaklar else div
        return gbd.get(k, []), bbd.get(k)

    oyunlar, tabanlar = [], []
    for k in kaynaklar:
        g = gbd.get(k) or []
        b = bbd.get(k)
        if g and b:
            oyunlar.extend(g)
            tabanlar.append((b, len(g)))
    if not oyunlar:
        return [], None
    toplam = sum(n for _, n in tabanlar) or 1
    base = {}
    for k in tabanlar[0][0]:
        parcalar = [(b.get(k), n) for b, n in tabanlar if b.get(k) is not None]
        if parcalar:
            base[k] = sum(v * n for v, n in parcalar) / sum(n for _, n in parcalar)
    return oyunlar, base


def analyze_fixture(fx, data):
    div = fx["div"]
    lg_games, base = _havuz_sec(div, data)
    if not base or len(lg_games) < 20:
        return None

    hs = team_stats(lg_games, fx["home"])
    as_ = team_stats(lg_games, fx["away"])
    nh, na = hs["n"]["home"], as_["n"]["away"]
    if nh + na < 4:
        return None  # veri yetersiz

    # --- hücum/savunma güçleri (ağırlıklı, ortalamaya çekilmiş)
    h_gf = shrink(per(hs, "home", "gf"), base["hg"], nh)
    h_ga = shrink(per(hs, "home", "ga"), base["ag"], nh)
    a_gf = shrink(per(as_, "away", "gf"), base["ag"], na)
    a_ga = shrink(per(as_, "away", "ga"), base["hg"], na)

    lam_h = (h_gf / base["hg"]) * (a_ga / base["hg"]) * base["hg"]
    lam_a = (a_gf / base["ag"]) * (h_ga / base["ag"]) * base["ag"]

    # xG harmanı (varsa) — %30 ağırlık
    hxg = shrink(per(hs, "home", "xg"), base["hxg"], hs["home"].get("xg_n", 0))
    axg = shrink(per(as_, "away", "xg"), base["axg"], as_["away"].get("xg_n", 0))
    hxga = shrink(per(hs, "home", "xg_ag"), base["axg"], hs["home"].get("xg_n", 0))
    axga = shrink(per(as_, "away", "xg_ag"), base["hxg"], as_["away"].get("xg_n", 0))
    lam_h = 0.7 * lam_h + 0.3 * (0.5 * hxg + 0.5 * axga)
    lam_a = 0.7 * lam_a + 0.3 * (0.5 * axg + 0.5 * hxga)
    lam_h = min(max(lam_h, 0.25), 4.2)
    lam_a = min(max(lam_a, 0.2), 4.0)

    # --- SAKATLIK / KADRO DÜZELTMESİ -------------------------------------
    squad = {"home": None, "away": None}
    adj_h = adj_a = 1.0
    if squads is not None:
        for side, team_name, div_code in (("home", fx["home"], div), ("away", fx["away"], div)):
            try:
                info = squads.injuries_for(team_name, div_code)
            except Exception:
                info = {"available": False, "players": []}
            if info.get("available") and info.get("players"):
                # "Ruled Out" = kesin eksik → ağır; yüzde ihtimaller → hafif
                severity = 0.0
                ruled = 0
                for p_ in info["players"]:
                    st = str(p_.get("status", ""))
                    if "ruled out" in st.lower():
                        severity += 1.0
                        ruled += 1
                    elif "%" in st:
                        try:
                            pct = int(re.sub(r"[^0-9]", "", st) or 100)
                        except Exception:
                            pct = 50
                        severity += 0.35 * (1 - pct / 100.0)
                mult = max(0.82, 1.0 - 0.035 * severity)   # en fazla %18 düşüş
                if side == "home":
                    adj_h = mult
                else:
                    adj_a = mult
                squad[side] = dict(count=len(info["players"]), ruled_out=ruled,
                                   mult=round(mult, 3),
                                   players=[dict(player=p_.get("player"), reason=p_.get("reason"),
                                                 return_date=p_.get("return_date"),
                                                 status=p_.get("status")) for p_ in info["players"]])
    lam_h *= adj_h
    lam_a *= adj_a

    grid = score_grid(lam_h, lam_a)
    mp = market_probs(grid)

    # --- korner modeli
    lc = base["hc"] + base["ac"]
    h_c = shrink(per(hs, "home", "corners"), base["hc"], hs["home"].get("corners_n", 0))
    a_c = shrink(per(as_, "away", "corners"), base["ac"], as_["away"].get("corners_n", 0))
    h_ca = shrink(per(hs, "home", "corners_ag"), base["ac"], hs["home"].get("corners_n", 0))
    a_ca = shrink(per(as_, "away", "corners_ag"), base["hc"], as_["away"].get("corners_n", 0))
    exp_h_corners = max(2.0, (h_c * 0.6 + a_ca * 0.4))
    exp_a_corners = max(1.8, (a_c * 0.6 + h_ca * 0.4))
    exp_corners = exp_h_corners + exp_a_corners
    corn = {ln: total_line_probs(exp_corners, ln) for ln in (8.5, 9.5, 10.5)}

    # --- KORNER MOTORU v2: ampirik + Poisson, 11.5 dahil, sakatlik carpanli
    km = None
    try:
        # sakatlik korner uretimini de vurur: iki takimin kadro carpaninin ortalamasi
        km = korner_model(fx, data, sakat_carpan=(adj_h * adj_a) ** 0.5)
    except Exception:
        km = None

    # --- kart modeli
    hy = shrink(per(hs, "home", "yellows"), base["hy"], hs["home"].get("yellows_n", 0))
    ay = shrink(per(as_, "away", "yellows"), base["ay"], as_["away"].get("yellows_n", 0))
    exp_cards = (hy + ay) * 1.06  # derbi/kritik maç düzeltmesi
    cards = {ln: total_line_probs(exp_cards, ln) for ln in (3.5, 4.5)}

    # --- ilk yarı
    ht_share = base.get("ht_share") or 0.45
    lam_ht = (lam_h + lam_a) * ht_share
    p_ht_over05 = min(0.97, 1 - math.exp(-lam_ht))

    # --- piyasa karşılaştırması / değer (edge)
    markets = []
    imp = implied([fx.get("oh"), fx.get("od"), fx.get("oa")])
    if imp:
        for name, p, o in (("Ev Sahibi Kazanır (1)", mp["p1"], fx["oh"]),
                           ("Beraberlik (X)", mp["px"], fx["od"]),
                           ("Deplasman Kazanır (2)", mp["p2"], fx["oa"])):
            if o and o > 1.01:
                markets.append(dict(label=name, model=p, market=imp[["1", "X", "2"].index(
                    "1" if "1)" in name else ("X" if "X)" in name else "2"))],
                    odds=o, edge=p - imp[["1", "X", "2"].index(
                        "1" if "1)" in name else ("X" if "X)" in name else "2"))]))
    oo, ou = fx.get("o_over"), fx.get("o_under")
    imp25 = implied([oo, ou])
    if imp25:
        markets.append(dict(label="2.5 Üst", model=mp["over25"], market=imp25[0], odds=oo, edge=mp["over25"] - imp25[0]))
        markets.append(dict(label="2.5 Alt", model=mp["under25"], market=imp25[1], odds=ou, edge=mp["under25"] - imp25[1]))
    # model içi diğer hatlar (piyasa oranı yoksa model olasılığı ile)
    for label, p in (("1.5 Üst", mp["over15"]), ("3.5 Üst", mp["over35"]),
                     ("KG Var", mp["btts"]), ("KG Yok", 1 - mp["btts"])):
        markets.append(dict(label=label, model=p, market=None, odds=None, edge=None))
    for ln, d in corn.items():
        if d:
            markets.append(dict(label=f"{ln} Korner Üst", model=d["over"], market=None, odds=None, edge=None))
            markets.append(dict(label=f"{ln} Korner Alt", model=d["under"], market=None, odds=None, edge=None))

    # --- KALİBRASYON: piyasa varsa modeli piyasayla harmanla (piyasa = en iyi tahminci)
    #     blend = 0.55*model + 0.45*piyasa  → aşırı uç olasılıkları dizginler
    MARKET_W = 0.45
    for m in markets:
        m["blend"] = m["model"]
        if m["market"] is not None:
            m["blend"] = (1 - MARKET_W) * m["model"] + MARKET_W * m["market"]
            m["edge"] = m["blend"] - m["market"]   # harman sonrası kalan değer
        m["fair"] = round(1 / m["blend"], 2) if m["blend"] > 0.02 else None

    # --- PIYASA RAPORU (tur 31): kullaniciya "piyasa ne diyor" gosterilsin.
    # Amac: %75 gibi bir sayiyi "banko" sanmayi onlemek. Marj ayiklanmis
    # (de-vig) piyasa olasiligi, ham model ve aradaki fark ayri ayri tutulur.
    for m in markets:
        mk = m.get("market")            # marj ayiklanmis piyasa olasiligi (0-1)
        md = m.get("model")
        od = m.get("odds")
        m["piyasa_ham"] = round(100.0 / od, 1) if od and od > 1.01 else None
        if mk is not None and md is not None:
            # model ve market IKISI DE 0-1 araliginda
            m["model_yuzde"] = round(md * 100.0, 1)
            m["piyasa_yuzde"] = round(mk * 100.0, 1)
            m["fark_puan"] = round((md - mk) * 100.0, 1)      # model - piyasa (puan)
        else:
            m["fark_puan"] = None
        # beklenen getiri: karar verirken kullanilan harman olasiligi x oran
        if m["blend"] and od:
            # blend 0-1 araliginda
            m["beklenen_getiri"] = round((m["blend"] * od - 1) * 100, 1)
        else:
            m["beklenen_getiri"] = None

    # --- "öne çıkan seçim": bariz hatları (1.5 Üst gibi) dışla, faydalı aralıkta en iyiyi seç
    TRIVIAL = {"1.5 Üst"}
    useful = [m for m in markets
              if m["label"] not in TRIVIAL and 0.50 <= m["blend"] <= 0.92]
    def usefulness(m):
        return m["blend"] + 1.6 * max(0.0, m.get("edge") or 0.0)
    best_model = max(useful, key=usefulness) if useful else (max(markets, key=lambda m: m["blend"]) if markets else None)

    # --- sıralama skoru: seçim olasılığı + değer + veri kalitesi (0-100)
    best = max([m for m in markets if m.get("edge") is not None], key=lambda m: m["edge"], default=None)
    edge_pos = max(0.0, best["edge"]) if best else 0.0
    dataq = min(len(lg_games), 240) / 240
    squad_penalty = 1.0 - 0.05 * ((1 - adj_h) / 0.18 + (1 - adj_a) / 0.18) / 2  # belirsizlik cezası
    score = (100 * (0.78 * (best_model["blend"] if best_model else 0.3)
                    + 0.14 * min(edge_pos, 0.07) / 0.07
                    + 0.08 * dataq)) * max(0.85, squad_penalty)
    score = min(max(score, 5), 96)
    conf = 100 * (best_model["blend"] if best_model else 0.3)  # "model güveni" = seçimin kalibre olasılığı

    # --- form (son 6 maç, tüm saha)
    def form(games, team):
        n = norm(team)
        seq = []
        for g in reversed(games):
            if norm(g["home"]) == n or norm(g["away"]) == n:
                is_h = norm(g["home"]) == n
                gf, ga = (g["hg"], g["ag"]) if is_h else (g["ag"], g["hg"])
                seq.append("G" if gf > ga else ("B" if gf == ga else "M"))
            if len(seq) >= 6:
                break
        return seq[::-1]

    ref_stats = data["ref_stats"].get(norm(fx.get("ref") or ""))
    return dict(
        div=div, league=fx["league"], date=fx["date"], time=fx["time"],
        home=fx["home"], away=fx["away"], referee=fx.get("ref") or "",
        lambdas=dict(home=round(lam_h, 2), away=round(lam_a, 2)),
        probs={k: round(v * 100, 1) for k, v in mp.items() if k != "scores"},
        scores=mp["scores"],
        corners=dict(expected=round(exp_corners, 1), home=round(exp_h_corners, 1),
                     away=round(exp_a_corners, 1),
                     lines={str(k): {"over": round(v["over"] * 100, 1), "under": round(v["under"] * 100, 1)}
                            for k, v in corn.items() if v},
                     v2=_korner_v2_cikti(km)),
        cards=dict(expected=round(exp_cards, 1),
                   lines={str(k): {"over": round(v["over"] * 100, 1), "under": round(v["under"] * 100, 1)}
                          for k, v in cards.items() if v}),
        first_half=dict(over05=round(p_ht_over05 * 100, 1),
                        ht_share_pct=round(ht_share * 100, 1),
                        second_half_share_pct=round((1 - ht_share) * 100, 1)),
        markets=[dict(label=m["label"], model=round(m["blend"] * 100, 1),
                      raw_model=round(m["model"] * 100, 1),
                      market=(round(m["market"] * 100, 1) if m["market"] is not None else None),
                      odds=m["odds"], edge=(round(m["edge"] * 100, 1) if m["edge"] is not None else None),
                      piyasa_ham=m.get("piyasa_ham"), fark_puan=m.get("fark_puan"),
                      model_yuzde=m.get("model_yuzde"), piyasa_yuzde=m.get("piyasa_yuzde"),
                      beklenen_getiri=m.get("beklenen_getiri"),
                      piyasa_var=(m.get("market") is not None),
                      fair=m["fair"]) for m in
                 sorted(markets, key=lambda m: -(m["edge"] if m["edge"] is not None else -9))],
        best_value=dict(label=best["label"], edge=round(best["edge"] * 100, 1), odds=best["odds"]) if best and best["edge"] > 0.008 else None,
        best_model_pick=dict(label=best_model["label"], model=round(best_model["blend"] * 100, 1)) if best_model else None,
        confidence=round(conf, 1),
        score=round(score, 1),
        form=dict(home=form(lg_games, fx["home"]), away=form(lg_games, fx["away"])),
        samples=dict(home_home_matches=nh, away_away_matches=na),
        squad=squad,
        lambda_adj=dict(home=round(adj_h, 3), away=round(adj_a, 3)),
        referee_stats=ref_stats,
    )


# ---------------------------------------------------------------- veri yükleme

def build_data():
    # 1) ÖN İNDİRME: tüm CSV'ler tek seferde, paralel.
    #    Sıralı indirme 35 dosyada ~65 s sürüyordu (Render zaman aşımına takılıyordu).
    istekler = []
    for div in DIVS:
        if div in SPORTOTO_DIVS:
            continue          # football-data'da yok -> indirme denemesi = 2s timeout x 34
        sezonlar = ["2627"] if div in ("EC", "SC0") else ["2627", "2526"]
        for sz in sezonlar:
            istekler.append((f"{FD_URL}/mmz4281/{sz}/{div}.csv",
                             os.path.join(CACHE, f"{div}_{sz}.csv")))
    toplu_indir(istekler)

    games_by_div = defaultdict(list)
    base_by_div = {}
    ref_cards = defaultdict(lambda: [0.0, 0.0])
    for div in DIVS:
        if div in SPORTOTO_DIVS:
            continue          # gecmis istatistik yok (yalnizca ESPN fiksturu)
        if div in ("EC", "SC0"):  # alt ligler: sadece güncel sezon
            games_by_div[div] = load_results(div, "2627", 1.0)
        else:
            games_by_div[div] = load_results(div, "2627", 1.0) + load_results(div, "2526", 0.35)
        b = league_baseline(games_by_div[div])
        if b:
            base_by_div[div] = b
        for g in games_by_div[div]:
            if g["ref"] and g["hy"] is not None and g["ay"] is not None:
                rec = ref_cards[norm(g["ref"])]
                rec[0] += (g["hy"] + g["ay"] + 2 * (g["hr"] or 0) + 2 * (g["ar"] or 0)) * g["w"]
                rec[1] += g["w"]
    ref_stats = {k: dict(matches=int(v[1]), avg_cards=round(v[0] / v[1], 2))
                 for k, v in ref_cards.items() if v[1] >= 3}
    return dict(games_by_div=games_by_div, base_by_div=base_by_div, ref_stats=ref_stats)


def news(team, limit=6, query=None, lang="tr"):
    """Google News RSS — 'neler konuşuluyor'."""
    q = urllib.parse.quote(query or team)
    if lang != "tr":
        loc = {"en": ("en-GB", "GB", "GB:en"), "de": ("de", "DE", "DE:de"), "es": ("es", "ES", "ES:es"),
               "it": ("it", "IT", "IT:it"), "fr": ("fr", "FR", "FR:fr")}.get(lang, ("en-GB", "GB", "GB:en"))
        url = f"https://news.google.com/rss/search?q={q}&hl={loc[0]}&gl={loc[1]}&ceid={loc[2]}"
        path = os.path.join(CACHE, "news_" + norm(team)[:40] + "_" + lang + ".xml")
        try:
            raw = _get(url, path, max_age=1800)
            root = ET.fromstring(raw)
        except Exception:
            return []
        out = []
        for item in root.iter("item"):
            title = (item.findtext("title") or "").strip()
            if title:
                out.append(dict(title=title, link=(item.findtext("link") or "").strip(),
                                date=(item.findtext("pubDate") or "").strip(), source=""))
            if len(out) >= limit:
                break
        return out
    url = f"https://news.google.com/rss/search?q={q}&hl=tr&gl=TR&ceid=TR:tr"
    path = os.path.join(CACHE, "news_" + norm(team)[:40] + ".xml")
    try:
        raw = _get(url, path, max_age=1800)
        root = ET.fromstring(raw)
    except Exception:
        return []
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        src = item.findtext("{http://news.google.com/rss}source") or ""
        if title:
            out.append(dict(title=title, link=link, date=pub, source=src))
        if len(out) >= limit:
            break
    return out


def fixtures_for(date_str=None, force=False):
    """Fikstur listesi — football-data + ESPN birlesik.

    Onceden yalnizca football-data okunuyordu; bu yuzden ESPN ligleri
    (kupalar, Hollanda 1. Lig, MLS, Suudi Arabistan...) listede hic
    gorunmuyordu. Artik tek gun verilirse yalnizca o gun ESPN'e sorulur.
    """
    # yalnizca baslamamis maclar istenir -> tum fikstur de ayni kurala uyar
    if date_str:
        return tum_fikstur(force=force, tarihler=[date_str])
    return tum_fikstur(force=force)


def scan(date_str=None, top=6, min_conf=0):
    data = build_data()
    out = []
    # yalnizca henuz baslamamis maclar + TSİ saatleri
    for f in sadece_baslamamis(fixtures_for(date_str)):
        a = analyze_fixture(f, data)
        if a and a["score"] >= min_conf:
            out.append(a)
    out.sort(key=lambda a: (a.get("date") or "", a.get("time") or "", -a["score"]))
    return (out if not top else out[:top]), len(out)


def evaluate_pick(home, away, div, pick_text, data=None):
    """Kullanıcının yapıştırdığı tahmini değerlendirir."""
    data = data or build_data()
    fx = dict(div=div, league=DIVS.get(div, div), date="", time="",
              home=home, away=away, ref="", oh=None, od=None, oa=None,
              o_over=None, o_under=None)
    a = analyze_fixture(fx, data)
    if not a:
        return dict(error="Bu maç için yeterli istatistik yok (lig kodu veya takım adı hatalı olabilir).")

    _t = unicodedata.normalize("NFKD", str(pick_text or "")).encode("ascii", "ignore").decode().lower()
    p = " " + re.sub(r"[^a-z0-9]+", " ", _t).strip() + " "
    C, P, F = a["corners"]["lines"], a["probs"], a["first_half"]

    def cl(line):
        return C.get(line, {}).get("over", 50.0)

    mapping = [
        # (aranacak kalıp, etiket, olasılık) — uzun kalıplar önce denenir
        ("2 5 ust", "2.5 Üst", P["over25"]), ("25ust", "2.5 Üst", P["over25"]),
        ("over 2 5", "2.5 Üst", P["over25"]), ("2 5 alt", "2.5 Alt", P["under25"]),
        ("under 2 5", "2.5 Alt", P["under25"]),
        ("3 5 ust", "3.5 Üst", P["over35"]), ("3 5 alt", "3.5 Alt", P["under35"]),
        ("1 5 ust", "1.5 Üst", P["over15"]), ("1 5 alt", "1.5 Alt", P["over15"] and 100 - P["over15"]),
        ("4 5 ust", "4.5 Üst", P["over45"]),
        ("8 5 korner ust", "8.5 Korner Üst", cl("8.5")),
        ("8 5 korner alt", "8.5 Korner Alt", 100 - cl("8.5")),
        ("9 5 korner ust", "9.5 Korner Üst", cl("9.5")),
        ("9 5 korner alt", "9.5 Korner Alt", 100 - cl("9.5")),
        ("10 5 korner ust", "10.5 Korner Üst", cl("10.5")),
        ("10 5 korner alt", "10.5 Korner Alt", 100 - cl("10.5")),
        ("korner ust", "9.5 Korner Üst", cl("9.5")),
        ("korner alt", "9.5 Korner Alt", 100 - cl("9.5")),
        ("kg var", "KG Var", P["btts"]), ("karsilikli", "KG Var", P["btts"]),
        ("kg yok", "KG Yok", 100 - P["btts"]),
        ("ilk yari 0 5 ust", "İY 0.5 Üst", F["over05"]),
        ("iy 0 5 ust", "İY 0.5 Üst", F["over05"]),
        (" kart", "Kart (4.5 Üst)", a["cards"]["lines"].get("4.5", {}).get("over", 50)),
        ("cifte sans", "Çifte Şans (1X)", P["p1"] + P["px"]),
        ("1x", "Çifte Şans (1X)", P["p1"] + P["px"]),
        ("ev sahibi", "Ev Sahibi Kazanır (1)", P["p1"]),
        ("deplasman", "Deplasman Kazanır (2)", P["p2"]),
        ("beraberlik", "Beraberlik (X)", P["px"]),
        (" 1 ", "Ev Sahibi Kazanır (1)", P["p1"]),
        (" 2 ", "Deplasman Kazanır (2)", P["p2"]),
        (" x ", "Beraberlik (X)", P["px"]),
        ("ms 1", "Ev Sahibi Kazanır (1)", P["p1"]),
        ("ms 2", "Deplasman Kazanır (2)", P["p2"]),
    ]
    hit = None
    for pat, label, prob in mapping:
        if pat in p:
            hit = (label, prob)
            break
    if not hit:
        return dict(error="Tahmin metni tanınamadı. Örnek: '2.5 Üst', 'KG Var', 'MS 1', '9.5 Korner Üst'",
                    analysis=a)
    label, prob = hit
    verdict = ("Güçlü" if prob >= 70 else "Makul" if prob >= 58 else
               "Riskli" if prob >= 45 else "Zayıf")
    return dict(pick=label, model_prob=round(prob, 1), verdict=verdict,
                comment=("İstatistikler bu tercihi destekliyor." if prob >= 70 else
                         "Tercih mantıklı ama garanti değil; %30-40 ters sonuç ihtimali var." if prob >= 58 else
                         "İstatistikler bu tercihin arkasında durmuyor; model tersini daha olası görüyor."),
                analysis=a)


if __name__ == "__main__":
    t0 = time.time()
    top, total = scan(None, top=8)
    print(f"taranan fikstür: {total} | süre: {time.time()-t0:.1f}s")
    for a in top:
        print(f"[{a['score']:>5.1f}|{a['confidence']:>5.1f}%] {a['league']:<18} {a['home']} - {a['away']}  "
              f"1X2 {a['probs']['p1']}/{a['probs']['px']}/{a['probs']['p2']}  "
              f"λ {a['lambdas']['home']}-{a['lambdas']['away']}  "
              f"{a['best_value']['label'] if a['best_value'] else '-'} (edge {a['best_value']['edge'] if a['best_value'] else 0})")


# ============================================================ BAĞLAM MOTORU
# Haber + sakatlık + fikstür bağlamını analiz çıktısına katar.
# C şıkkı: "bağlam kontrolü" her maçta görünsün.

_BAGLAM_ANAHTAR = [
    # (anahtar kelimeler, etiket, yön, ağırlık)
    ("sakat|injured|injury|sakatlık|sakatlik", "Sakatlık haberi", "risk", 3),
    ("cezalı|cezali|kırmızı kart|kirmizi kart|suspend", "Ceza / kart cezası", "risk", 3),
    ("hoca|teknik direktör|teknik direktor|manager|antrenör|antrenor|istifa", "Hoca / teknik direktör", "risk", 2),
    ("transfer|bomba transfer|imza", "Transfer haberi", "notr", 1),
    ("derbi|derby", "Derbi", "risk", 2),
    ("avrupa|europe|uefa|şampiyonlar ligi|sampiyonlar ligi|konferans", "Avrupa maçı", "risk", 3),
    ("yorgun|fatigue|fikstür yoğun|fikstur yogun", "Yorgunluk", "risk", 2),
    ("kriz|baskı|baski|eleştiri|elestiri|tartışma|tartisma", "Kulüp içi gerginlik", "risk", 2),
    ("rekor|seri|yenilmez|invincible|çıkış|çikis", "Olumlu seri", "notr", 1),
    ("iddia|bahis|oran|favori", "Piyasa konuşması", "notr", 1),
]


def baglam_tara(basliklar, takim):
    """Haber başlıklarından bağlam sinyalleri çıkar."""
    import unicodedata as _u
    def _n(x):
        return _u.normalize("NFKD", str(x or "")).encode("ascii", "ignore").decode().lower()

    bulunan = []
    for b in (basliklar or []):
        t = _n(b)
        for kalip, etiket, yon, agirlik in _BAGLAM_ANAHTAR:
            if re.search(kalip, t):
                bulunan.append(dict(etiket=etiket, yon=yon, agirlik=agirlik,
                                    baslik=str(b)[:110]))
    # aynı etiketten tek kayıt
    out, gorulen = [], set()
    for s in bulunan:
        if s["etiket"] in gorulen:
            continue
        gorulen.add(s["etiket"])
        out.append(s)
    return out


def fikstur_yogunlugu(takim, div, gun=14):
    """Takımın son 14 günde kaç maçı var — yorgunluk göstergesi."""
    try:
        rows = load_results(div, season_codes()[0], 1.0) if False else []
    except Exception:
        rows = []
    return {"mac_sayisi": 0, "not": "takvim verisi yok"}


def baglam_skoru(sinyaller):
    """Bağlam sinyallerinden 0-100 risk skoru. Yüksek = daha riskli."""
    if not sinyaller:
        return 0, "bilinmiyor"
    puan = sum(s["agirlik"] for s in sinyaller if s["yon"] == "risk")
    puan = min(puan * 10, 100)
    if puan >= 60:
        return puan, "yuksek"
    if puan >= 30:
        return puan, "orta"
    return puan, "dusuk"


def edge_tablosu(a):
    """Tüm marketlerde model-piyasa farkı. |edge| >= 10 olanlar fırsat."""
    out = []
    for m in a.get("markets", []):
        e = m.get("edge")
        if e is None:
            continue
        out.append(dict(label=m["label"], model=m["model"], market=m["market"],
                        edge=round(e, 1), odds=m.get("odds"), fair=m.get("fair")))
    out.sort(key=lambda x: -abs(x["edge"]))
    return out


def en_buyuk_firsat(a):
    """En yüksek POZITIF edge — yani model piyasadan daha iyimser.
    Negatif edge firsat degil, KACIN sinyalidir."""
    t = edge_tablosu(a)
    if not t:
        return None
    poz = [m for m in t if m["edge"] > 0]
    if not poz:
        return dict(label="—", edge=0, model=None, market=None, odds=None,
                    buyuk_mu=False, not_="Piyasa ile model ayni fikirde, deger yok")
    best = max(poz, key=lambda x: x["edge"])
    best["buyuk_mu"] = best["edge"] >= 10
    return best


def kacinilacak(a):
    """Modelin piyasadan COK kotumsar oldugu market — bahis alma."""
    t = edge_tablosu(a)
    neg = [m for m in t if m["edge"] < -8]
    if not neg:
        return None
    return min(neg, key=lambda x: x["edge"])


def birim_onerisi(prob, odds, banko_birim=100):
    """Ceyrek Kelly — muhafazakar. Donen: (birim, aciklama)."""
    try:
        p, o = float(prob) / 100.0, float(odds)
    except Exception:
        return 0.0, "hesaplanamadi"
    if o <= 1.01 or p <= 0:
        return 0.0, "gecersiz oran"
    kelly = (p * o - 1) / (o - 1)
    if kelly <= 0:
        return 0.0, "deger yok (negatif Kelly)"
    ceyrek = kelly * 0.25
    birim = round(min(ceyrek * banko_birim, 5.0), 1)   # max 5 birim
    if birim < 0.5:
        return 0.0, "cok kucuk deger"
    return birim, f"Kelly %{kelly*100:.0f} -> ceyrek %{ceyrek*100:.0f}"
