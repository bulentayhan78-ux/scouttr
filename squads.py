"""
ScoutTR — Kadro / Sakatlık / Kamuoyu modülü

Kaynaklar (ücretsiz, key gerektirmez):
  - premierinjuries.com   : Premier Lig resmi sakatlık tablosu (oyuncu, sebep, dönüş tarihi, durum %)
  - Google News RSS       : sakatlık/kadro haberleri + "neler düşünüyorlar" (analiz/yorum/tahmin) akışı
  - OpenLigaDB            : Bundesliga takım listeleri (kadro kontrolü için)
"""
import os, re, time, unicodedata, urllib.request, urllib.parse
import xml.etree.ElementTree as ET
from bs4 import BeautifulSoup

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "cache")
os.makedirs(CACHE, exist_ok=True)
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def _cached(url, name, max_age=3600 * 3):
    path = os.path.join(CACHE, name)
    if os.path.exists(path) and (time.time() - os.path.getmtime(path)) < max_age:
        return open(path, "rb").read()
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as r:
        data = r.read()
    open(path, "wb").write(data)
    return data


def norm(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


# ---------------------------------------------------------------- sakatlık

# premierinjuries.com isimleri ↔ football-data isimleri
PL_ALIASES = {
    "manutd": "manchesterunited", "manunited": "manchesterunited",
    "mancity": "manchestercity", "nottmforest": "nottinghamforest",
    "tottenhamhotspur": "tottenham", "wolverhamptonwanderers": "wolves",
    "brightonhovealbion": "brighton", "afcbournemouth": "bournemouth",
    "newcastleunited": "newcastle", "westhamunited": "westham",
    "leedsunited": "leeds", "leicestercity": "leicester",
    "ipswichtown": "ipswich", "sunderlandafc": "sunderland",
    "coventrycity": "coventry", "hullcity": "hull", "stokecity": "stoke",
    "swanseacity": "swansea", "norwichcity": "norwich", "watfordfc": "watford",
    "burnleyfc": "burnley", "evertonfc": "everton", "arsenalfc": "arsenal",
    "chelseafc": "chelsea", "liverpoolfc": "liverpool",
}


def _canon(name):
    n = norm(name)
    return PL_ALIASES.get(n, n)


def premier_league_injuries():
    """{'arsenal': [{player, reason, detail, return_date, status}, ...], ...}"""
    try:
        raw = _cached("https://www.premierinjuries.com/injury-table.php", "pl_injuries.html")
    except Exception:
        return {}
    soup = BeautifulSoup(raw.decode("utf-8", "ignore"), "html.parser")
    table = soup.find("table")
    if not table:
        return {}
    out, cur = {}, None
    for tr in table.find_all("tr"):
        cells = tr.find_all(["td", "th"])
        if len(cells) == 1:
            txt = cells[0].get_text(" ", strip=True)
            name = re.sub(r"\s+\d+\s*$", "", txt).strip()
            cur = _canon(name)
            out.setdefault(cur, [])
            continue
        if cur is None or len(cells) < 5:
            continue
        vals = [c.get_text(" ", strip=True) for c in cells]
        if vals[0].strip().lower() == "player":   # sadece başlık satırı
            continue
        def cut(v, prefix):
            return re.sub(r"^\s*" + prefix + r"\s*", "", v, flags=re.I).strip()
        out[cur].append(dict(
            player=cut(vals[0], "Player"),
            reason=cut(vals[1], "Reason") if len(vals) > 1 else "",
            detail=cut(vals[2], "Further Detail")[:220] if len(vals) > 2 else "",
            return_date=cut(vals[3], "Potential Return") if len(vals) > 3 else "",
            status=vals[5] if len(vals) > 5 else (vals[4] if len(vals) > 4 else ""),
        ))
    return {k: v for k, v in out.items() if v}


def injuries_for(team, div=None):
    """Bir takımın sakatlık listesi. Takım adı esnek eşleşir."""
    if div and div not in ("E0", "E1"):
        return dict(source="—", available=False, players=[],
                    note="Bu lig için ücretsiz sakatlık tablosu yok. Aşağıdaki haber akışını kullan.")
    table = premier_league_injuries()
    if not table:
        return dict(source="premierinjuries.com", available=False, players=[],
                    note="Kaynak şu an yanıt vermedi.")
    n = _canon(team)
    key = None
    for k in table:
        if k == n or (len(n) > 4 and n in k) or (len(k) > 4 and k in n):
            key = k
            break
    if not key:
        return dict(source="premierinjuries.com", available=True, players=[],
                    note="Bu takım Premier Lig tablosunda bulunamadı.")
    players = table[key]
    return dict(source="premierinjuries.com", team=key, available=True,
                count=len(players), players=players,
                ruled_out=[p for p in players if "ruled out" in str(p.get("status", "")).lower()])


# ---------------------------------------------------------------- haber / kamuoyu

def news_query(query, limit=8, lang="tr"):
    """Google News RSS arama; dil bölgesine göre."""
    loc = {"tr": ("tr", "TR", "TR:tr"), "en": ("en-GB", "GB", "GB:en"),
           "de": ("de", "DE", "DE:de"), "es": ("es", "ES", "ES:es"),
           "it": ("it", "IT", "IT:it"), "fr": ("fr", "FR", "FR:fr")}.get(lang, ("en-GB", "GB", "GB:en"))
    url = (f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}"
           f"&hl={loc[0]}&gl={loc[1]}&ceid={loc[2]}")
    name = f"news_{norm(query)[:38]}_{lang}.xml"
    try:
        raw = _cached(url, name, max_age=1800)
        root = ET.fromstring(raw)
    except Exception:
        return []
    out = []
    for item in root.iter("item"):
        out.append(dict(
            title=(item.findtext("title") or "").strip(),
            link=(item.findtext("link") or "").strip(),
            date=(item.findtext("pubDate") or "").strip(),
            source=(item.findtext("{http://news.google.com/rss}source") or "").strip(),
        ))
        if len(out) >= limit:
            break
    return out


# "Neler düşünüyorlar" — uzman/medya yorumu arayan sorgular
OPINION_Q = {
    "tr": ["{home} {away} maç yorumu analiz", "{home} {away} tahmin iddaa",
           "{home} sakat cezalı kadro", "{away} sakat cezalı kadro",
           "{home} son dakika", "{away} son dakika"],
    "en": ["{home} vs {away} prediction preview", "{home} vs {away} team news",
           "{home} injury news", "{away} injury news",
           "{home} press conference", "{away} betting tips"],
    "de": ["{home} {away} Prognose Analyse", "{home} Verletzte Sperren",
           "{away} Verletzte Sperren", "{home} {away} Vorschau"],
    "es": ["{home} {away} pronóstico previa", "{home} lesionados bajas",
           "{away} lesionados bajas"],
    "it": ["{home} {away} pronostico analisi", "{home} infortuni squalifiche",
           "{away} infortuni squalifiche"],
    "fr": ["{home} {away} pronostic analyse", "{home} blessés suspendus",
           "{away} blessés suspendus"],
}

LANG_BY_DIV = {"T1": "tr", "E0": "en", "E1": "en", "SC0": "en",
               "D1": "de", "D2": "de", "SP1": "es", "SP2": "es",
               "I1": "it", "I2": "it", "F1": "fr",
               "N1": "en", "P1": "en", "B1": "en", "G1": "en"}


def opinion_feed(team, div="E0", limit=10, away=None):
    """Medyanın ne yazdığı: maç yorumu + kadro/sakatlık + tahmin akışı."""
    lang = LANG_BY_DIV.get(div, "en")
    qs = OPINION_Q.get(lang, OPINION_Q["en"])
    items = []
    for q in qs:
        try:
            qq = q.format(team=team, home=team, away=away or team)
        except (KeyError, IndexError):
            qq = q.replace("{team}", team)
        items += news_query(qq, limit=4, lang=lang)
    seen, out = set(), []
    for it in items:
        t = it["title"]
        if not t or norm(t) in seen:
            continue
        seen.add(norm(t))
        low = t.lower()
        it["tag"] = ("kadro" if any(k in low for k in ("kadro", "sakat", "cezalı", "injur", "team news", "verletz", "baja", "lesion", "blessé", "suspend"))
                     else "tahmin" if any(k in low for k in ("tahmin", "iddaa", "prediction", "betting", "analyse", "analiz", "pronostic", "pronostico", "prognose"))
                     else "yorum")
        out.append(it)
        if len(out) >= limit:
            break
    return out


def match_briefing(home, away, div):
    """Bir maç için kadro + sakatlık + kamuoyu özeti."""
    lang = LANG_BY_DIV.get(div, "en")
    inj_home = injuries_for(home, div)
    inj_away = injuries_for(away, div)
    return dict(
        injuries=dict(home=inj_home, away=inj_away),
        opinion=dict(home=opinion_feed(home, div, 9, away=away),
                      away=opinion_feed(away, div, 9, away=home)),
        lang=lang,
        note=("Sakatlık tablosu yalnızca Premier Lig/Championship için doğrudan mevcut; "
              "diğer liglerde kadro haberleri medya akışından geliyor."),
    )


if __name__ == "__main__":
    import json
    print("PL sakatlık tablosu:", len(premier_league_injuries()), "takım")
    a = injuries_for("Arsenal", "E0")
    print(f"\nArsenal: {a.get('count')} sakat — kaynak: {a['source']}")
    for p in a["players"][:6]:
        print(f"  • {p['player']:<22} {p['reason']:<24} dönüş: {p['return_date']:<12} {p['status']}")
    b = injuries_for("Fenerbahce", "T1")
    print(f"\nFenerbahçe: doğrudan tablo yok ({b['available']}) → {b['note']}")
    print("\nFenerbahçe medya akışı:")
    for it in opinion_feed("Fenerbahçe", "T1", 6):
        print(f"  [{it['tag']}] {it['title'][:78]}")
