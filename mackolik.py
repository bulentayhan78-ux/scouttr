"""Mackolik canli skor kaynagi.

NEDEN VAR
---------
ESPN'in TUM lig katalogu 220 lig (sports.core.api.espn.com) ve Turkiye'den
yalnizca `tur.1` var. Ziraat Turkiye Kupasi ESPN'de HIC YOK — 20+ farkli
slug denendi, dunya listesinde de gorunmuyor. Ayni sekilde Ozbekistan,
Myanmar, bazi Afrika/Asya ligleri ESPN kapsami disinda.

Mackolik bunlari veriyor. Bu modul Mackolik'in kendi JSON ucunu okur.

403 SORUNU COZULDU
------------------
Onceki denemede ayni adres 403 donuyordu. Sebep: istekte
`sports[]=Basketball&sports[]=Tennis` parametreleri vardi. Yalnizca
`sports[]=Soccer` gonderildiginde sunucu 200 + ~170 KB JSON veriyor.
Tarayici motoru, cerez veya imza GEREKMIYOR.

Kullanim
--------
    import mackolik
    mackolik.canli()            # su anda oynananlar
    mackolik.maclar("2026-12-03")   # o gunun tum futbol maclari
"""

import json
import time
import urllib.request
import urllib.error
import datetime as _dt

TZ = 3                                   # Turkiye Saati
_URL = ("https://www.mackolik.com/perform/p0/ajax/components/"
        "competition/livescores/json?sports[]=Soccer&matchDate={t}")
_UA = {
    "User-Agent": ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/131.0 Safari/537.36"),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "tr-TR,tr;q=0.9",
    "Referer": "https://www.mackolik.com/futbol/canli-sonuclar",
}
_TTL = 60                                # saniye — canli skor icin yeterli
_cache = {}


# ------------------------------------------------------------------ yardimci
def _ham(tarih):
    """Bir gunun ham JSON'u (onbellekli). Hata -> None."""
    hit = _cache.get(tarih)
    if hit and (time.time() - hit[1]) < _TTL:
        return hit[0]
    try:
        istek = urllib.request.Request(_URL.format(t=tarih), headers=_UA)
        with urllib.request.urlopen(istek, timeout=20) as r:
            d = json.loads(r.read())
        if d.get("status") != "success":
            return None
        veri = d.get("data") or {}
        _cache[tarih] = (veri, time.time())
        return veri
    except Exception:
        if hit:                          # eski veri varsa onu kullan
            return hit[0]
        return None


def _tsi(ms):
    """mstUtc (epoch ms) -> 'DD/MM/YYYY', 'HH:MM' Turkiye Saati."""
    if not ms:
        return "", ""
    try:
        dt = _dt.datetime.fromtimestamp(int(ms) / 1000.0, _dt.timezone.utc)
        dt = dt + _dt.timedelta(hours=TZ)
        return f"{dt.day:02d}/{dt.month:02d}/{dt.year}", f"{dt.hour:02d}:{dt.minute:02d}"
    except Exception:
        return "", ""


def _lig(comp):
    """'Turkiye · Ziraat Turkiye Kupasi' biciminde okunur lig adi."""
    if not comp:
        return "Mackolik"
    ulke = ((comp.get("country") or {}).get("name") or "").strip()
    ad = (comp.get("name") or "").strip()
    if ulke and ad:
        return f"{ulke} · {ad}"
    return ad or ulke or "Mackolik"


def _sayi(x):
    try:
        return int(x)
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ ana API
def maclar(tarih=None):
    """Bir gunun TUM futbol maclari (Mackolik).

    tarih: 'YYYY-MM-DD' (Mackolik bicimi). None -> bugun.
    Donen kayitlar live.scoreboard() ile ayni alan adlarini kullanir ki
    dogrudan ayni listelere karistirilabilsin.
    """
    if not tarih:
        tarih = (_dt.datetime.now(_dt.timezone.utc)
                 + _dt.timedelta(hours=TZ)).strftime("%Y-%m-%d")
    veri = _ham(tarih)
    if not veri:
        return []
    comps = veri.get("competitions") or {}
    ms = veri.get("matches") or {}
    out = []
    for m in ms.values():
        comp = comps.get(m.get("competitionId")) or {}
        # yalnizca futbol (istek zaten Soccer ama yine de suz)
        if (comp.get("sport") or "S").upper() not in ("S", ""):
            continue
        skor = m.get("score") or {}
        skor_ev = _sayi(skor.get("home"))
        skor_dep = _sayi(skor.get("away"))
        d, s = _tsi(m.get("mstUtc"))
        durum = {"live": "in", "pre": "pre", "post": "post"}.get(
            str(m.get("state") or "").lower(), "pre")
        ev = (m.get("homeTeam") or {}).get("name") or ""
        dep = (m.get("awayTeam") or {}).get("name") or ""
        if not (ev and dep):
            continue
        out.append(dict(
            id="mk" + str(m.get("id") or ""),
            slug="",                    # istatistik icin tek-lig adresi yok
            name=f"{ev} - {dep}",
            home=ev, away=dep,
            home_short=ev, away_short=dep,
            home_logo="", away_logo="",
            home_score=skor_ev, away_score=skor_dep,
            state=durum,
            detail="",
            clock="",
            desc="",
            date=d, time=s,
            _raw_date="",
            venue="",
            div="MK",
            lig_not=_lig(comp),
            lig=_lig(comp),
            kaynak="mackolik",
            mk_substate=m.get("substate") or "",
            mk_status=m.get("status") or "",
            mk_code=m.get("iddaaCode") or "",
        ))
    out.sort(key=lambda x: (x.get("time") or "99:99", x.get("home") or ""))
    return out


def canli(tarih=None):
    """Su anda oynanan Mackolik maclari (state == 'in')."""
    gunler = [tarih] if tarih else None
    if gunler is None:
        # TSİ'de gun degistiysa onceki gun de taranmali (gece maclari)
        bugun = (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=TZ))
        gunler = [bugun.strftime("%Y-%m-%d"),
                  (bugun - _dt.timedelta(days=1)).strftime("%Y-%m-%d")]
    out, gorulen = [], set()
    for g in gunler:
        for m in maclar(g):
            if m.get("state") == "in" and m["id"] not in gorulen:
                gorulen.add(m["id"])
                out.append(m)
    return out


def baslamamis(tarih=None):
    """Henuz baslamamis Mackolik maclari (state == 'pre')."""
    return [m for m in maclar(tarih) if m.get("state") == "pre"]


# ------------------------------------------------------------------ eslesme
def ayni_mac(a, b, tolerans_dk=45):
    """Iki kayit ayni maci mi gosteriyor? (ESPN vs Mackolik tekrari)

    Takim adlari farkli yazilir: ESPN 'Adelaide United FC' vs Mackolik
    'Adelaide Utd'. Bu yuzden biri digerinin onekiyse ve baslama saati
    yakinsa ayni mac sayilir.
    """
    def norm(s):
        s = (s or "").lower()
        for x, y in (("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"),
                     ("ö", "o"), ("ç", "c"), ("â", "a"), ("é", "e"),
                     ("î", "i"), ("û", "u")):
            s = s.replace(x, y)
        return "".join(ch for ch in s if ch.isalnum())

    def benzer(x, y):
        x, y = norm(x), norm(y)
        if not x or not y:
            return False
        if x == y:
            return True
        kisa, uzun = (x, y) if len(x) <= len(y) else (y, x)
        return len(kisa) >= 5 and uzun.startswith(kisa)

    # saat yakinsa
    try:
        h1, m1 = (a.get("time") or "0:0").split(":")
        h2, m2 = (b.get("time") or "0:0").split(":")
        fark = abs((int(h1) * 60 + int(m1)) - (int(h2) * 60 + int(m2)))
        if fark > tolerans_dk:
            return False
    except Exception:
        pass
    ev = benzer(a.get("home"), b.get("home")) and benzer(a.get("away"), b.get("away"))
    capraz = benzer(a.get("home"), b.get("away")) and benzer(a.get("away"), b.get("home"))
    return ev or capraz


def eksikler(mevcut, tarih=None, durum="pre"):
    """`mevcut` listesinde OLMAYAN Mackolik maclari.

    mevcut: live.scoreboard()/engine.fixtures_for() kayitlari.
    Boylece Ziraat Kupasi gibi ESPN'de olmayan maclar yakalanir.
    """
    adaylar = maclar(tarih) if durum is None else [
        m for m in maclar(tarih) if m.get("state") == durum]
    out = []
    for m in adaylar:
        if any(ayni_mac(m, e) for e in mevcut):
            continue
        out.append(m)
    return out


if __name__ == "__main__":
    import sys
    g = sys.argv[1] if len(sys.argv) > 1 else None
    ms = maclar(g)
    print(f"{len(ms)} mac")
    from collections import Counter
    print(Counter(m["state"] for m in ms))
    for m in ms[:30]:
        print(f"  {m['time']} {m['state']:5} {m['home'][:22]:22} "
              f"{m['home_score']}-{m['away_score']} {m['away'][:22]:22} | {m['lig']}")
