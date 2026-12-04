"""
ScoutTR — API-Football entegrasyonu (opsiyonel)

Ücretsiz plan: https://dashboard.api-football.com/register  → 100 istek/gün, kredi kartı yok.
Anahtar yoksa modül sessizce "yok" der; program çalışmaya devam eder.

Sağladıkları:
  - Sakatlıklar (player, reason, type) — TÜM ligler, Süper Lig dahil
  - Cezalılar (suspensions)
  - Muhtemel 11 (lineups, maçtan ~1 saat önce)
  - Takım arama / lig-takım eşleştirme

Kota koruması: cevaplar diske cache'lenir (varsayılan 6 saat), böylece
aynı maçı defalarca açsan da 1 istek harcanır.
"""
import os, json, time, unicodedata, re
import urllib.request as _req

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "cache", "apifootball")
os.makedirs(CACHE, exist_ok=True)

API_KEY = (os.environ.get("API_FOOTBALL_KEY") or "").strip()
HOST = "https://v3.football.api-sports.io"
TTL = int(os.environ.get("API_FOOTBALL_TTL", "21600"))  # 6 saat


def enabled():
    return bool(API_KEY)


def _norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _get(path, params, tag, ttl=None):
    """Kota dostu: diske cache + tek istek."""
    ttl = ttl or TTL
    key = tag + "_" + _norm(json.dumps(params, sort_keys=True))[:60]
    f = os.path.join(CACHE, key + ".json")
    if os.path.exists(f) and (time.time() - os.path.getmtime(f)) < ttl:
        try:
            return json.load(open(f))
        except Exception:
            pass
    q = "&".join(f"{k}={_req.quote(str(v))}" for k, v in params.items())
    url = f"{HOST}/{path}?{q}"
    r = _req.Request(url, headers={"x-apisports-key": API_KEY, "Accept": "application/json"})
    try:
        with _req.urlopen(r, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", "ignore"))
    except Exception as e:
        return {"error": str(e), "response": []}
    json.dump(data, open(f, "w"))
    return data


# --- lig eşleştirme: football-data kodu → API-Football league id
LEAGUE_IDS = {
    "T1": 203, "E0": 39, "E1": 40, "SP1": 140, "SP2": 141, "I1": 135,
    "I2": 136, "D1": 78, "D2": 79, "F1": 61, "N1": 88, "P1": 94,
    "B1": 144, "G1": 197, "SC0": 179,
}
SEASON = int(os.environ.get("API_FOOTBALL_SEASON", "2026"))


def find_team(name, div):
    """Takım adı → API-Football team id (lig içinde arar)."""
    lid = LEAGUE_IDS.get(div)
    if not lid:
        return None
    # 1) lig takım listesinden eşleştir (tek istek, cache'li)
    d = _get("teams", {"league": lid, "season": SEASON}, f"teams_{div}")
    n = _norm(name)
    for t in (d.get("response") or []):
        team = t.get("team") or {}
        tn = _norm(team.get("name"))
        if tn == n or (len(n) > 4 and (n in tn or tn in n)):
            return team.get("id")
    # 2) ligde yoksa genel arama
    d2 = _get("teams", {"search": name}, "search_" + _norm(name)[:30])
    for t in (d2.get("response") or []):
        return (t.get("team") or {}).get("id")
    return None


def injuries(team_name, div):
    """Takımın sakat + cezalı listesi (tüm ligler)."""
    if not enabled():
        return {"available": False, "reason": "no_key",
                "note": "API_FOOTBALL_KEY tanımlı değil. Ücretsiz anahtar: dashboard.api-football.com"}
    tid = find_team(team_name, div)
    if not tid:
        return {"available": False, "reason": "team_not_found",
                "note": "Takım API-Football veritabanında bulunamadı."}
    d = _get("injuries", {"team": tid, "season": SEASON}, f"inj_{tid}")
    out = []
    for it in (d.get("response") or []):
        p = it.get("player") or {}
        out.append(dict(player=p.get("name"), reason=p.get("reason"),
                        type=p.get("type"), team=team_name,
                        fixture=(it.get("fixture") or {}).get("date")))
    return {"available": True, "source": "API-Football", "team_id": tid,
            "count": len(out), "players": out,
            "ruled_out": [x for x in out if str(x.get("type", "")).lower() in ("missingfixture", "questionable")]}


def lineups(fixture_id=None, home=None, away=None, div=None):
    """Muhtemel 11 (maçtan ~20-60 dk önce yayınlanır)."""
    if not enabled():
        return {"available": False, "note": "API anahtarı yok."}
    if fixture_id:
        d = _get("fixtures/lineups", {"fixture": fixture_id}, f"lin_{fixture_id}", ttl=1800)
        return {"available": bool(d.get("response")), "response": d.get("response") or []}
    return {"available": False, "note": "fixture_id gerekli."}


def quota():
    """Kalan kota bilgisi (1 istek harcar)."""
    if not enabled():
        return {"enabled": False}
    d = _get("status", {}, "status", ttl=300)
    resp = (d.get("response") or {})
    req = resp.get("requests") or {}
    return {"enabled": True, "current": req.get("current"), "limit_day": req.get("limit_day"),
            "account": (resp.get("account") or {}).get("email")}


if __name__ == "__main__":
    print("API anahtarı:", "VAR" if enabled() else "YOK")
    if enabled():
        print("kota:", quota())
        for team, div in (("Fenerbahce", "T1"), ("Arsenal", "E0")):
            r = injuries(team, div)
            print(f"\n{team}: {r.get('count')} kayıt — {r.get('source', r.get('reason'))}")
            for p in (r.get("players") or [])[:6]:
                print(f"  • {p['player']:<24} {str(p.get('type')):<16} {p.get('reason')}")
