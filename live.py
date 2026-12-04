"""
live.py — ESPN canlı veri katmanı (ScoutTR)
==========================================
ESPN'in ücretsiz, anahtarsız public API'sini kullanır:
  site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard
  site.api.espn.com/apis/site/v2/sports/soccer/{slug}/summary?event={id}

Sağladığı veriler
-----------------
  • Canlı skor + dakika + devre (1H / HT / 2H / FT)
  • Korner sayısı (wonCorners)
  • Sarı kart / kırmızı kart (yellowCards / redCards)
  • Şut, isabetli şut, top hakimiyeti
  • Maç öncesi oran (odds) — varsa

18 ligin tamamı desteklenir. Anahtar gerekmez.
"""

import json
import time
import urllib.request
import urllib.error
import unicodedata

# ---------------------------------------------------------------- lig eşlemesi
ESPN_SLUG = {
    "T1":  "tur.1",
    "E0":  "eng.1", "E1": "eng.2", "E2": "eng.3", "E3": "eng.4",
    "SP1": "esp.1", "SP2": "esp.2",
    "I1":  "ita.1", "I2":  "ita.2",
    "D1":  "ger.1", "D2":  "ger.2",
    "F1":  "fra.1",
    "N1":  "ned.1",
    "P1":  "por.1",
    "B1":  "bel.1",
    "G1":  "gre.1",
    "SC0": "sco.1",
    # --- v2: 34 lig daha (yalnizca ESPN, gecmis istatistik yok) ---
    "ARG1": "arg.1", "BRA1": "bra.1", "MEX1": "mex.1", "USA1": "usa.1",
    "CHN1": "chn.1", "JPN1": "jpn.1", "AUS1": "aus.1", "AUT1": "aut.1",
    "SUI1": "sui.1", "DEN1": "den.1", "NOR1": "nor.1", "SWE1": "swe.1",
    "CZE1": "cze.1", "ROU1": "rou.1", "RUS1": "rus.1", "ISR1": "isr.1",
    "IRL1": "irl.1", "WAL1": "wal.1", "RSA1": "rsa.1", "KSA1": "ksa.1",
    "IND1": "ind.1", "IDN1": "idn.1", "THA1": "tha.1",
    "WCQ": "fifa.worldq.uefa",
    "UCL": "uefa.champions", "UEL": "uefa.europa", "UECL": "uefa.europa.conf",
    "FAC": "eng.fa", "LCUP": "eng.league_cup", "DFBP": "ger.dfb_pokal",
    "KNVB": "ned.cup", "LIB": "conmebol.libertadores",
    "CCC": "concacaf.champions", "ACLE": "afc.champions",
    # --- v3 (tur 29): ulke kupalari + eleme turlari. ESPN'de dogrulandi. ---
    "ESPC": "esp.copa_del_rey",     # Ispanya Kral Kupasi  (10 mac)
    "ITAC": "ita.coppa_italia",     # Italya Kupasi
    "FRAC": "fra.coupe_de_france",  # Fransa Kupasi       (11 mac)
    "ENGT": "eng.trophy",           # Ingiltere EFL Trophy
    "UCLQ": "uefa.champions_qual",  # Sampiyonlar Ligi elemesi
    "UELQ": "uefa.europa_qual",     # Avrupa Ligi elemesi (12 mac)
    "USC":  "uefa.super_cup",       # UEFA Super Kupa
    "MEXC": "mex.copa_mx",          # Meksika Kupasi
    "USOC": "usa.open",             # ABD Open Cup
    "ARGC": "arg.copa",             # Arjantin Kupasi
    # --- v4 (tur 30): alt ligler. ESPN'de dogrulandi. ---
    "N2": "ned.2",     # Hollanda Eerste Divisie  (5 mac)
    "F2": "fra.2",     # Fransa Ligue 2           (6 mac)
    "E5": "eng.5",     # Ingiltere National League
    "T2": "tur.2",     # Turkiye 1. Lig
    "I3": "ita.3",     # Italya Serie C
    "MYS1": "mys.1",   # Malezya Super Ligi
    "SGP1": "sgp.1",   # Singapur Premier Ligi
    # --- v5 (tur 34): ESPN dunya listesinden bulunan eksikler ---
    "ACL2": "afc.cup",          # AFC Sampiyonlar Ligi 2  <- SU AN CANLI MACLAR BURADA
    "U17WC": "fifa.world.u17",  # FIFA U17 Dunya Kupasi
    "URU1": "uru.1",            # Uruguay
    "PAR1": "par.1",            # Paraguay
    "BOL1": "bol.1",            # Bolivya
    "HON1": "hon.1",            # Honduras
    "GUA1": "gua.1",            # Guatemala
    "MEX2": "mex.2",            # Meksika 2. Lig
    "ARG2": "arg.2",            # Arjantin 2. Lig
    "BRA2": "bra.2",            # Brezilya Serie B
    "CLUBF": "club.friendly",   # Kulup dostluk maclari
}

# ESPN → football-data isim farkları (alt-dize eşleşmesi yetmeyenler)
ALIAS = {
    "ohleuven": "oudheverleeleuven",
    "ohleuvenn": "oudheverleeleuven",
    "stgilloise": "unionstgilloise",
    "standard": "standardliege",
    "gent": "kaagent",
    "genk": "racinggenk",
    "mechelen": "kvmechelen",
    "kortrijk": "kvkortrijk",
    "westerlo": "kvcwesterlo",
    "charleroi": "royalcharleroisc",
    "sttruiden": "sinttruidense",
    "waregem": "zultewaregem",
    "beveren": "waaslandbeveren",
    "leuven": "oudheverleeleuven",
    "brugges": "cerclebrugge",
    "inter": "internazionale",
    "milan": "acmilan",
    "roma": "asroma",
    "lazio": "sslazio",
    "napoli": "sscnapoli",
    "juventus": "juventus",
    "betis": "realbetis",
    "sociedad": "realsociedad",
    "madrid": "realmadrid",
    "atletico": "atleticomadrid",
    "athletic": "athleticbilbao",
    "vigo": "celta",
    "dortmund": "borussiadortmund",
    "munchen": "bayernmunchen",
    "munich": "bayernmunchen",
    "leverkusen": "bayerleverkusen",
    "leipzig": "rbleipzig",
    "frankfurt": "eintrachtfrankfurt",
    "wolfsburg": "vflwolfsburg",
    "stuttgart": "vfb",
    "freiburg": "scfreiburg",
    "bremen": "werderbremen",
    "mainz": "mainz05",
    "augsburg": "fc"
}

_TTL = 90          # canlı veri önbelleği (saniye)
_cache = {}        # (key, ts) -> data


def _get(url, timeout=20):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                          "AppleWebKit/537.36 (KHTML, like Gecko) "
                          "Chrome/120.0 Safari/537.36",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _cached(key, fn, ttl=_TTL):
    hit = _cache.get(key)
    if hit and time.time() - hit[1] < ttl:
        return hit[0]
    try:
        val = fn()
    except Exception:
        return hit[0] if hit else None
    _cache[key] = (val, time.time())
    return val


# ---------------------------------------------------------------- yardımcılar
def flat(s):
    """Türkçe/aksan/rakam/noktalama temizleyici — karşılaştırma anahtarı."""
    s = unicodedata.normalize("NFD", str(s or ""))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = (s.lower()
         .replace("ı", "i").replace("ş", "s").replace("ğ", "g")
         .replace("ç", "c").replace("ö", "o").replace("ü", "u").replace("ß", "ss"))
    return "".join(c for c in s if c.isalnum())


def _alias(name):
    f = flat(name)
    return ALIAS.get(f, f)


def isim_eslesir(a, b):
    """İki takım adı aynı takımı gösteriyor mu? (alt-dize + alias)"""
    fa, fb = _alias(a), _alias(b)
    if not fa or not fb:
        return False
    if fa == fb:
        return True
    # kısa olan uzunun içinde geçiyor mu (min 4 karakter)
    if len(fa) >= 4 and fa in fb:
        return True
    if len(fb) >= 4 and fb in fa:
        return True
    return False


def _yyyymmdd(dmy):
    """'29/11/2026' -> '20261129'"""
    if not dmy:
        return None
    p = str(dmy).replace("-", "/").split("/")
    if len(p) != 3:
        return None
    return f"{p[2]}{int(p[1]):02d}{int(p[0]):02d}"


# ---------------------------------------------------------------- scoreboard
def scoreboard(slug, date_dmy=None, timeout=None):
    """Bir ligin belirli günündeki maçlar."""
    ds = _yyyymmdd(date_dmy)
    url = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}/scoreboard"
    if ds:
        url += f"?dates={ds}"
    key = ("sb", slug, ds, timeout)

    def go():
        try:
            d = _get(url, timeout=timeout) if timeout else _get(url)
        except Exception:
            return []          # yavas/hatali lig listeyi kilitlemesin
        out = []
        for e in d.get("events", []):
            c = (e.get("competitions") or [{}])[0]
            st = c.get("status") or {}
            comps = c.get("competitors") or []
            if len(comps) < 2:
                continue
            home = next((x for x in comps if x.get("homeAway") == "home"), comps[0])
            away = next((x for x in comps if x.get("homeAway") == "away"), comps[1])
            out.append(dict(
                id=str(e.get("id")),
                slug=slug,
                name=e.get("name", ""),
                home=home.get("team", {}).get("displayName", ""),
                away=away.get("team", {}).get("displayName", ""),
                home_short=home.get("team", {}).get("shortDisplayName", ""),
                away_short=away.get("team", {}).get("shortDisplayName", ""),
                home_logo=home.get("team", {}).get("logo", ""),
                away_logo=away.get("team", {}).get("logo", ""),
                home_score=home.get("score"),
                away_score=away.get("score"),
                state=(st.get("type") or {}).get("state", "pre"),   # pre | in | post
                detail=(st.get("type") or {}).get("detail", ""),     # "45'", "FT", "HT"
                clock=st.get("displayClock", ""),
                desc=(st.get("type") or {}).get("description", ""),
                date=(e.get("date") or "")[:10],
                _raw_date=e.get("date") or "",
                venue=(c.get("venue") or {}).get("fullName", ""),
            ))
        return out

    return _cached(key, go, ttl=_TTL) or []


def dunya_tarama(dates_yyyymmdd=None, ofsetler=None):
    """ESPN'in TUM DUNYA skor listesi (tek istek).

    Bazi turnuvalar (Kadin dostluk, Isvec play-off, Copa Chile...) tek tek
    cagrilamiyor ama bu listede gorunuyor. 68+ ligi tek tek taramak yerine
    bu ucuz cagri eksikleri yakalar.

    Donen kayitlar scoreboard() ile ayni yapida + 'div' alani.
    """
    import datetime as _dt
    # TARIH PENCERESI (tur 35): TSİ 00:00-06:00 arasi oynanan maclar UTC'de
    # onceki gune duser (orn. MLS 23:30 TSİ = 20:30 UTC ayni gun, ama
    # 01:30 TSİ maci = 22:30 UTC onceki gun). Tek gun taramak bunlari
    # kaciriyordu. ofsetler=[0] eski davranis, [-1,0] dun+bugun.
    if ofsetler is None:
        ofsetler = [0]
    gunler = []
    if dates_yyyymmdd:
        gunler = [dates_yyyymmdd]
    else:
        bugun = _dt.datetime.now(_dt.timezone.utc).date()
        for off in ofsetler:
            gunler.append((bugun + _dt.timedelta(days=off)).strftime("%Y%m%d"))

    def go():
        out = []
        for ds in gunler:
            out.extend(_dunya_gun(ds))
        return out

    def _dunya_gun(ds):
        url = (f"https://site.api.espn.com/apis/site/v2/sports/soccer"
               f"/all/scoreboard?dates={ds}")
        d = _get(url) or {}
        out = []
        for e in d.get("events", []):
            c = (e.get("competitions") or [{}])[0]
            st = c.get("status") or {}
            comps = c.get("competitors") or []
            if len(comps) < 2:
                continue
            home = next((x for x in comps if x.get("homeAway") == "home"), comps[0])
            away = next((x for x in comps if x.get("homeAway") == "away"), comps[1])
            note = (c.get("altGameNote") or "").strip()
            out.append(dict(
                id=str(e.get("id")),
                slug="",                      # istatistik icin tek-lig slug'i yok
                name=e.get("name", ""),
                home=home.get("team", {}).get("displayName", ""),
                away=away.get("team", {}).get("displayName", ""),
                home_short=home.get("team", {}).get("shortDisplayName", ""),
                away_short=away.get("team", {}).get("shortDisplayName", ""),
                home_logo=home.get("team", {}).get("logo", ""),
                away_logo=away.get("team", {}).get("logo", ""),
                home_score=home.get("score"),
                away_score=away.get("score"),
                state=(st.get("type") or {}).get("state", "pre"),
                detail=(st.get("type") or {}).get("detail", ""),
                clock=st.get("displayClock", ""),
                desc=(st.get("type") or {}).get("description", ""),
                date=(e.get("date") or "")[:10],
                _raw_date=e.get("date") or "",
                venue=(c.get("venue") or {}).get("fullName", ""),
                div="DUNYA",
                lig_not=note,                 # "Copa Chile, Semifinals" gibi
            ))
        return out

    return _cached(("dunya", tuple(gunler)), go, ttl=_TTL) or []


def scoreboard_guns(ahead=3, behind=1):
    """Tüm liglerde son N + gelecek M günün maçları (tek havuz)."""
    import datetime as _dt
    today = _dt.date.today()
    days = []
    for off in range(-behind, ahead + 1):
        d = today + _dt.timedelta(days=off)
        days.append(f"{d.day:02d}/{d.month:02d}/{d.year}")

    def go():
        # PARALEL (tur 42): onceden 79 lig x N gun SERI cagriliyordu.
        # Render aginda tek bir yavas istek tum listeyi kilitliyordu
        # (/api/canli 200 saniyede donuyordu). Artik paralel + tek istek
        # 12 saniye sinirli; yavas lig atlanir, liste yine doner.
        import concurrent.futures as _cf
        isler = [(dmy, div, slug) for div, slug in ESPN_SLUG.items() for dmy in days]
        seen = {}

        def _bir(a):
            dmy, div, slug = a
            try:
                return div, scoreboard(slug, dmy, timeout=12)
            except Exception:
                return div, []

        try:
            with _cf.ThreadPoolExecutor(max_workers=16) as ex:
                for div, evs in ex.map(_bir, isler):
                    for ev in evs:
                        ev["div"] = div
                        seen[ev["id"]] = ev
        except Exception:
            pass
        return list(seen.values())

    return _cached(("all", ahead, behind), go, ttl=_TTL) or []


def canli_maclar():
    """Şu anda oynanan (state == 'in') maçlar."""
    return [m for m in scoreboard_guns(ahead=0, behind=0) if m["state"] == "in"]


# ---------------------------------------------------------------- maç istatistiği
_STAT_MAP = {
    "wonCorners":      "korner",
    "yellowCards":     "sari",
    "redCards":        "kirmizi",
    "totalShots":      "sut",
    "shotsOnTarget":   "isabetli_sut",
    "possessionPct":   "hakimiyet",
    "foulsCommitted":  "faul",
    "offsides":        "ofsayt",
    "saves":           "kurtaris",
}


def mac_istatistigi(event_id, slug):
    """Korner, kart, şut vb. — canlı veya bitmiş maç."""
    def go():
        url = (f"https://site.api.espn.com/apis/site/v2/sports/soccer/{slug}"
               f"/summary?event={event_id}")
        d = _get(url)
        out = {"home": {}, "away": {}, "var": False}
        teams = ((d.get("boxscore") or {}).get("teams") or [])
        for t in teams:
            side = (t.get("homeAway") or "").lower()
            if side not in ("home", "away"):
                continue
            for s in t.get("statistics") or []:
                key = _STAT_MAP.get(s.get("name"))
                if not key:
                    continue
                val = s.get("displayValue")
                try:
                    val = float(val)
                except (TypeError, ValueError):
                    continue
                out[side][key] = val
        out["var"] = bool(out["home"] or out["away"])
        # toplamlar
        if out["var"]:
            for k in ("korner", "sari", "kirmizi", "sut"):
                h = out["home"].get(k, 0) or 0
                a = out["away"].get(k, 0) or 0
                out.setdefault("toplam", {})[k] = round(h + a)
        return out

    return _cached(("st", event_id), go, ttl=_TTL) or {"home": {}, "away": {}, "var": False}


# ---------------------------------------------------------------- eşleştirme
def bizim_maci_bul(fixture, pool=None):
    """
    engine fikstürünü ESPN havuzundaki maçla eşleştirir.
    Döner: ESPN event dict veya None
    """
    if pool is None:
        pool = scoreboard_guns()
    h, a = fixture.get("home", ""), fixture.get("away", "")
    best, best_skor = None, 0
    for ev in pool:
        sk = 0
        if isim_eslesir(h, ev["home"]) or isim_eslesir(h, ev["away"]):
            sk += 1
        if isim_eslesir(a, ev["home"]) or isim_eslesir(a, ev["away"]):
            sk += 2          # deplasman eşleşmesi daha ayırt edici
        if sk > best_skor:
            best, best_skor = ev, sk
    return best if best_skor >= 3 else None


def canli_zenginlestir(analyses):
    """
    Analiz listesine canlı skor + korner + kart ekler.
    Her analizdeki 'canli' alanını doldurur; eşleşme yoksa None bırakır.
    """
    if not analyses:
        return analyses
    pool = scoreboard_guns()
    if not pool:
        return analyses
    for a in analyses:
        try:
            ev = bizim_maci_bul(a, pool)
        except Exception:
            ev = None
        if not ev:
            a["canli"] = None
            continue
        bilgi = dict(
            durum=ev["state"],            # pre | in | post
            dakika=ev["clock"] or ev["detail"],
            detay=ev["desc"] or ev["detail"],
            ev_sahibi_skor=ev["home_score"],
            deplasman_skor=ev["away_score"],
            ev_sahibi=ev["home"],
            deplasman=ev["away"],
            mac_id=ev["id"],
            slug=ev["slug"],
        )
        if ev["state"] in ("in", "post"):
            st = mac_istatistigi(ev["id"], ev["slug"])
            if st.get("var"):
                bilgi["korner"] = dict(
                    ev=st["home"].get("korner", 0),
                    dep=st["away"].get("korner", 0),
                    toplam=(st.get("toplam") or {}).get("korner", 0),
                )
                bilgi["kart"] = dict(
                    sari=(st["home"].get("sari", 0) or 0) + (st["away"].get("sari", 0) or 0),
                    kirmizi=(st["home"].get("kirmizi", 0) or 0) + (st["away"].get("kirmizi", 0) or 0),
                )
                bilgi["sut"] = dict(
                    ev=st["home"].get("sut", 0), dep=st["away"].get("sut", 0),
                    isabet_ev=st["home"].get("isabetli_sut", 0),
                    isabet_dep=st["away"].get("isabetli_sut", 0),
                )
                bilgi["hakimiyet"] = dict(
                    ev=st["home"].get("hakimiyet"), dep=st["away"].get("hakimiyet"),
                )
        a["canli"] = bilgi
    return analyses


if __name__ == "__main__":
    print("=== CANLI MAÇLAR ===")
    cls = canli_maclar()
    print(f"{len(cls)} maç oynanıyor")
    for m in cls[:10]:
        print(f"  [{m['div']}] {m['home']} {m['home_score']}-{m['away_score']} "
              f"{m['away']}  ({m['clock']})")
    print("\n=== TÜM HAVUZ ===")
    pool = scoreboard_guns()
    print(f"{len(pool)} maç")
    from collections import Counter
    print(" durumlar:", Counter(m["state"] for m in pool).most_common())
