"""Sahadan.com canli skor kaynagi.

NEDEN VAR
---------
ESPN Turkiye'den yalnizca `tur.1` veriyor; Ziraat Turkiye Kupasi, Ozbekistan,
Polonya kupasi gibi turnuvalar ESPN'de HIC yok. Mackolik bunlari veriyor ama
canli istatistik (korner/sut) vermiyor.

Sahadan.com ucuncu kaynak olarak eklendi ve cok daha zengin veri veriyor:
  - dakika, skor, DEVRE SKORU (hts/fts) — Mackolik'te yok
  - mac durumu: Fixture / Playing / Played / Postponed
  - iddaa mac kodu (bahis sitesiyle eslestirme icin)
  - sezon, hafta, hakem bilgisi

Cloudflare YOK, cerez istemiyor: duz HTTP + HTML icindeki Nuxt JSON.

TEKNIK
------
Sayfa Nuxt ile render ediliyor ve tum veri
`<script type="application/json">` icinde "devalue" formatinda duruyor:
referans tabanli duz bir dizi. Bir sayi `arr[i]` referansidir; metin/skor
degerleri dolayli olarak cozulur.
"""

import json
import re
import time
import urllib.request
import datetime as _dt

TZ = 3                                   # Turkiye Saati
_URL = "https://www.sahadan.com/canli-sonuclar"
_UA = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/131.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8",
}
_TTL = 60
_cache = {"t": 0, "liste": None, "hata": None}

# Sahadan durum -> bizim durum
_DURUM = {
    "fixture": "pre",
    "playing": "in",
    "played": "post",
    "postponed": "post",
    "cancelled": "post",
    "abandoned": "post",
    "interrupted": "in",
    "halftime": "in",
}


def _ham_html():
    """Sayfayi indir (onbellekli). Hata -> None."""
    if _cache["liste"] is not None and (time.time() - _cache["t"]) < _TTL:
        return _cache["liste"]
    try:
        istek = urllib.request.Request(_URL, headers=_UA)
        with urllib.request.urlopen(istek, timeout=25) as r:
            html = r.read().decode("utf-8", "ignore")
        _cache["liste"] = html
        _cache["t"] = time.time()
        _cache["hata"] = None
        return html
    except Exception as e:
        _cache["hata"] = f"{type(e).__name__}: {str(e)[:80]}"
        return _cache["liste"]        # eski veri varsa onu kullan


def _arr(html):
    """Nuxt devalue dizisini cikar."""
    if not html:
        return None
    m = re.search(r'<script[^>]*type="application/json"[^>]*>(.*?)</script>',
                  html, re.S)
    if not m:
        return None
    try:
        a = json.loads(m.group(1))
        return a if isinstance(a, list) else None
    except Exception:
        return None


def _duz(arr, v, derinlik=0):
    """Referansi coz: sayi -> arr[sayi], zincirleme."""
    if derinlik > 12:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        if 0 <= v < len(arr):
            c = arr[v]
            if isinstance(c, (dict, list)):
                return _duz(arr, c, derinlik + 1)
            return c
        return v
    return v


def _dict(arr, v, derinlik=0):
    """Referans -> sozluk (tamamen cozulmus)."""
    if derinlik > 12:
        return None
    if isinstance(v, int) and 0 <= v < len(arr):
        c = arr[v]
        if isinstance(c, dict):
            return _dict(arr, c, derinlik + 1)
        return None
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            # Sozluk icindeki degerler de ref olabilir: {'id': 37} -> arr[37]
            if isinstance(x, int) and not isinstance(x, bool) and 0 <= x < len(arr):
                c = arr[x]
                if isinstance(c, (dict, list)):
                    out[k] = _dict(arr, c, derinlik + 1)
                else:
                    out[k] = c
            else:
                out[k] = x
        return out
    return None


def _alan(arr, d, anahtar):
    """Sozlukten tek alan, referanslari cozerek."""
    if not isinstance(d, dict):
        return None
    if anahtar not in d:
        return None
    return _duz(arr, d[anahtar])


def _tsi(utc_str):
    """'2026-12-03 10:00:00' (UTC) -> ('03/12/2026', '13:00') TSİ."""
    try:
        dt = _dt.datetime.strptime(str(utc_str)[:19], "%Y-%m-%d %H:%M:%S")
        dt = dt + _dt.timedelta(hours=TZ)
        return f"{dt.day:02d}/{dt.month:02d}/{dt.year}", f"{dt.hour:02d}:{dt.minute:02d}"
    except Exception:
        return "", ""


def _takim(arr, d):
    """team_A / team_B sozlugu -> ad."""
    if not isinstance(d, dict):
        return ""
    ad = d.get("display_name")
    if ad is None:
        ad = d.get("name")
    ad = _duz(arr, ad) if ad is not None else ""
    if not isinstance(ad, str):
        ad = _duz(arr, d.get("tla_name")) or ""
    return str(ad or "").strip()


def _iddaa(arr, it):
    """iddaa mac kodu (extras sozlugunun icinde)."""
    ex = _dict(arr, it.get("extras"))
    if not isinstance(ex, dict):
        return None
    for k in ("iddaa_code", "iddaa"):
        v = ex.get(k)
        if v not in (None, "", False):
            return v
    return None


def maclar():
    """Sahadan'daki TUM maclar (bugun + cevre gunler).

    Donen kayitlar live.scoreboard() ile ayni alan adlarini kullanir:
    id, home, away, home_score, away_score, state, clock, date, time,
    div, lig_not, lig, kaynak='sahadan'.
    """
    arr = _arr(_ham_html())
    if not arr:
        return []
    out = []
    for it in arr:
        if not (isinstance(it, dict) and "team_A" in it and "team_B" in it):
            continue
        ev = _takim(arr, _dict(arr, it["team_A"]))
        dep = _takim(arr, _dict(arr, it["team_B"]))
        if not (ev and dep):
            continue
        durum_ham = str(_alan(arr, it, "status") or "").lower()
        durum = _DURUM.get(durum_ham, "pre")
        utc = _alan(arr, it, "date_time_utc") or ""
        d, s = _tsi(utc)
        dk = _alan(arr, it, "minute")
        periyot = _alan(arr, it, "period") or ""
        dakika = ""
        if durum == "in":
            if dk:
                dakika = f"{dk}'"
            elif "Half" in str(periyot) and "Second" not in str(periyot):
                dakika = "İY"
        elif durum == "post":
            dakika = "BİTTİ"
        out.append(dict(
            id="sh" + str(_alan(arr, it, "id") or ""),
            slug="",
            name=f"{ev} - {dep}",
            home=ev, away=dep,
            home_short=ev, away_short=dep,
            home_logo="", away_logo="",
            home_score=_alan(arr, it, "fts_A"),
            away_score=_alan(arr, it, "fts_B"),
            state=durum,
            detail=dakika,
            clock=dakika,
            desc=str(periyot or ""),
            date=d, time=s,
            _raw_date=str(utc or ""),
            venue="",
            div="SH",
            lig_not="",
            lig="",
            kaynak="sahadan",
            sh_ht=dict(ev=_alan(arr, it, "hts_A"), dep=_alan(arr, it, "hts_B")),
            # iddaa kodu mac kaydinda DEGIL, extras sozlugunun icinde:
            # {'iddaa': 3377860, 'iddaa_code': 3377860, 'iddaa_live': False}
            sh_iddaa=_iddaa(arr, it),
            sh_hafta=_alan(arr, it, "round"),
            sh_sezon=_alan(arr, it, "season_id"),
        ))
    # lig adlarini doldur (competitions listesinden)
    _lig_ata(arr, out)
    out.sort(key=lambda x: (x.get("time") or "99:99"))
    return out


def _lig_ata(arr, mac_listesi):
    """Mac kayitlarina lig adi ekle.

    Sahadan mac kaydinda lig adi dogrudan yok; competitions agacindan
    (competition -> matches -> mac id) geriye dogru eslestirilir.
    """
    # id -> lig adi
    id2lig = {}
    for it in arr:
        if not isinstance(it, dict) or "matches" not in it:
            continue
        ad = it.get("name")
        ad = _duz(arr, ad) if ad is not None else None
        if not isinstance(ad, str) or not ad:
            continue
        malz = it.get("matches")
        # matches: id listesi (referans)
        try:
            if isinstance(malz, int) and 0 <= malz < len(arr):
                malz = arr[malz]
        except Exception:
            malz = None
        if not isinstance(malz, list):
            continue
        for mid in malz[:400]:
            if isinstance(mid, int) and 0 <= mid < len(arr):
                c = arr[mid]
                if isinstance(c, dict):
                    kk = _alan(arr, c, "id")
                    if kk is not None:
                        id2lig[str(kk)] = ad
    for m in mac_listesi:
        kk = str(m["id"])[2:]
        lig = id2lig.get(kk)
        if lig:
            m["lig"] = lig
            m["lig_not"] = lig


def canli():
    """Su anda oynanan sahadan maclari (state == 'in')."""
    return [m for m in maclar() if m.get("state") == "in"]


def baslamamis():
    """Henuz baslamamis sahadan maclari."""
    return [m for m in maclar() if m.get("state") == "pre"]


def durum():
    """Kaynak saglik bilgisi (teshis icin)."""
    h = _ham_html()
    arr = _arr(h)
    return dict(
        html_var=bool(h),
        html_bayt=len(h) if h else 0,
        json_var=bool(arr),
        json_uzunluk=len(arr) if arr else 0,
        hata=_cache.get("hata"),
        onbellek_yas=round(time.time() - _cache["t"], 1) if _cache["t"] else None,
    )


if __name__ == "__main__":
    import sys
    print("durum:", durum())
    ms = maclar()
    print(f"\n{len(ms)} mac")
    from collections import Counter
    print(Counter(m["state"] for m in ms))
    for m in [x for x in ms if x["state"] == "in"]:
        print(f"  {m['clock']:>5} {m['home'][:22]:22} "
              f"{m['home_score']}-{m['away_score']} {m['away'][:22]:22} | {m['lig'][:34]}")
