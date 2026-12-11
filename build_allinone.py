#!/usr/bin/env python3
"""
Tek dosyalik ScoutTR uretici: arayuzu + ikonlari base64 olarak allinone.py icine gomer.
Boylece GitHub'a yuklemek icin sadece 3 dosya gerekir:
   allinone.py  engine.py  squads.py  (+ requirements.txt)
"""
import os, base64, json

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")


def b64(path):
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def collect():
    out = {}
    out["index.html"] = b64(os.path.join(STATIC, "index.html"))
    # korner.html TUR 33'te silindi
    dp = os.path.join(STATIC, "dogrulama.html")
    if os.path.exists(dp):
        out["dogrulama.html"] = b64(dp)
    bp = os.path.join(STATIC, "baski.html")
    if os.path.exists(bp):
        out["baski.html"] = b64(bp)
    pp = os.path.join(STATIC, "piyasa.html")
    if os.path.exists(pp):
        out["piyasa.html"] = b64(pp)
    out["manifest.json"] = b64(os.path.join(STATIC, "manifest.json"))
    out["sw.js"] = b64(os.path.join(STATIC, "sw.js"))
    ic = os.path.join(STATIC, "icons")
    if os.path.isdir(ic):
        for f in sorted(os.listdir(ic)):
            if f.endswith(".png"):
                out["icons/" + f] = b64(os.path.join(ic, f))
    return out


HEADER = '''#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ScoutTR — Futbol Analiz Motoru (TEK DOSYA SURUMU)

Bu dosya her seyi icerir: arayuz, ikonlar, model, API.
Yaninda engine.py ve squads.py olmali.

Calistirma:
    python allinone.py                 -> http://localhost:8000
    PORT=8080 python allinone.py

Bulut (Render/Railway) icin hazir: PORT ortam degiskenini okur.
"""
import os, sys, json, threading, urllib.parse, base64, time, re
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import engine
import squads

try:
    import apifootball
except Exception:
    apifootball = None
try:
    import push
except Exception:
    push = None
try:
    import telegram_bot
except Exception:
    telegram_bot = None
try:
    import live
except Exception:
    live = None
try:
    import banko
except Exception:
    banko = None
try:
    import dogrulama
except Exception:
    dogrulama = None
try:
    import canli_tempo
except Exception:
    canli_tempo = None

# GOL BASKISI MOTORU (tur 44): 0-100 baski puani, siralama, sinyal takibi.
try:
    import baski as baski_motoru
except Exception:
    baski_motoru = None

# PIYASA MOTORU (tur 46): mac oncesi ilk yari gol + 2.5 ust
try:
    import piyasa as piyasa_motoru
except Exception:
    piyasa_motoru = None


# ============================================================ GOMULU VARLIKLAR
_EMBEDDED = __EMBEDDED__


def asset(name):
    """Gomulu dosyayi dondur (yoksa None)."""
    raw = _EMBEDDED.get(name)
    if not raw:
        return None
    return base64.b64decode(raw)


# ============================================================ SURUM / TESHIS
_BASLANGIC = int(time.time())


def _modul_durumu():
    """Hangi modul gercekten yuklendi? (health + /api/teshis icin)"""
    import importlib
    out = {}
    for ad in ("engine", "squads", "live", "canli_tempo", "mackolik",
               "sahadan", "baski", "piyasa", "banko", "dogrulama",
               "apifootball", "push", "telegram_bot"):
        try:
            importlib.import_module(ad)
            out[ad] = True
        except Exception as e:
            out[ad] = str(e)[:80]
    return out


# ============================================================ UYGULAMA
_lock = threading.Lock()
_data = {"obj": None, "t": 0}
_scan_cache = {}          # key -> (zaman, sonuc)
SCAN_TTL = 180            # tarama sonucu 3 dakika gecerli
DATA_TTL = 1800           # istatistik verisi 30 dakika gecerli


_warming = {"running": False, "done": False}


_WARM_LOCK = threading.Lock()


def _warm_(derin=False):
    """Arka planda veriyi hazirla. Sunucu acilirken cagrilir."""
    if _warming["running"]:
        return
    _warming["running"] = True
    try:
        get_data()
        try:
            engine.fixtures_for(None)
        except Exception:
            pass
        _warming["done"] = True
        print("[warm] veri hazir", flush=True)
        if derin:
            # bugunun taramasini da isit -> ilk kullanici beklemesin
            try:
                do_scan(None, 0, [], force=True)
                print("[warm] bugun tarandi", flush=True)
            except Exception as e:
                print("[warm] tarama hata:", e, flush=True)
            # CANLI taramayi da isit (tur 41): aksi hâlde ilk acan kisi
            # 16 saniye bos ekran goruyordu.
            try:
                canli_tara(force=True)
                print("[warm] canli tarandi", flush=True)
            except Exception as e:
                print("[warm] canli hata:", e, flush=True)
    except Exception as e:
        print("[warm] hata:", e, flush=True)
    finally:
        _warming["running"] = False


def get_data(force=False):
    with _lock:
        stale = (time.time() - _data["t"]) > DATA_TTL
        if _data["obj"] is None or force or stale:
            _data["obj"] = engine.build_data()
            _data["t"] = time.time()
        return _data["obj"]


def do_scan(date_str, top, leagues, force=False):
    key = (date_str or "bugun", top, tuple(leagues))
    hit = _scan_cache.get(key)
    if hit and not force and (time.time() - hit[0]) < SCAN_TTL:
        return hit[1]
    data = get_data(force=force)

    # --- GUNLUK TARAMA: 7 gunluk toplu tarama YOK. Her gun ayri taranir. ---
    # Tarih verilmezse BUGUN taranir (TSİ).
    import datetime as _dt
    if not date_str:
        _t = _dt.datetime.utcnow() + _dt.timedelta(hours=3)
        date_str = f"{_t.day:02d}/{_t.month:02d}/{_t.year}"

    # o gun icin futbol verisi — ESPN'e SADECE o gun sorulur (17 istek)
    try:
        fixtures = engine.tum_fikstur(force=force, tarihler=[date_str])
    except Exception as e:
        print("[scan] fikstur hata:", e, flush=True)
        # ESPN çökse bile football-data ile devam et
        fixtures = [f for f in engine.load_fixtures(force=force)
                    if f.get("date") == date_str]
    if leagues:
        fixtures = [f for f in fixtures if f["div"] in leagues]

    # --- SADECE HENUZ BASLAMAMIS MACLAR ---
    # baslayan/biten maclar onerilmez; saatler TSİ'ye cevrilir
    ham = len(fixtures)
    fixtures = engine.sadece_baslamamis(fixtures)
    elenen = ham - len(fixtures)

    out = []
    istat_yok = []          # sadece-ESPN ligleri: fikstur var, gecmis istatistik yok
    for f in fixtures:
        a = engine.analyze_fixture(f, data)
        if not a and f.get("div") in getattr(engine, "SPORTOTO_DIVS", {}):
            istat_yok.append(dict(
                home=f.get("home"), away=f.get("away"), div=f.get("div"),
                league=f.get("league") or f.get("div"), date=f.get("date"),
                time=f.get("time"), istatistik_yok=True))
            continue
        if a:
            # Kullanici kurali: ALT bahis onerilmez -> vurgulanan secim UST olmali
            bm = a.get("best_model_pick") or {}
            lbl = bm.get("label") or ""
            if "Alt" in lbl or "Yok" in lbl:
                alternatif = None
                for m in a.get("markets") or []:
                    ml = m.get("label") or ""
                    if "Alt" in ml or "Yok" in ml:
                        continue
                    bl = (m.get("model") or 0)
                    if 50 <= bl <= 94 and (alternatif is None or bl > alternatif["model"]):
                        alternatif = dict(label=ml, model=round(bl, 1))
                a["best_model_pick"] = alternatif
            a["firsat"] = engine.en_buyuk_firsat(a)
            a["kacin"] = engine.kacinilacak(a)
            a["edge_tablo"] = engine.edge_tablosu(a)[:5]
            out.append(a)
    # saat sirasina gore (gun → saat); skor yalnizca esitlikte
    out.sort(key=lambda a: (a.get("date") or "", a.get("time") or "", -a["score"]))
    sliced = out if not top else out[:top]
    res = {"count": len(out), "items": sliced, "all_count": len(fixtures),
           "date": date_str,
           "istat_yok": istat_yok, "istat_yok_sayi": len(istat_yok),
           "elenen": elenen, "ham": ham,
           "tsi_simdi": engine.tr_simdi(),
           "not": "Yalnizca henuz baslamamis maclar listelenir. Saatler Turkiye Saati (UTC+3)."}
    _scan_cache[key] = (time.time(), res)
    if len(_scan_cache) > 40:
        for k in sorted(_scan_cache, key=lambda k: _scan_cache[k][0])[:20]:
            _scan_cache.pop(k, None)
    return res


_banko_cache = {"t": 0, "obj": None}


def get_banko(force=False):
    """Gunun bankosu / kuponu / korner bankosu. 6 dakika onbellek."""
    if not force and _banko_cache["obj"] and (time.time() - _banko_cache["t"]) < 360:
        return _banko_cache["obj"]
    res = do_scan(None, 0, [], force=force)          # None -> bugun
    items = res.get("items") or []
    obj = banko.gunluk_paket(items) if banko else {"hata": "banko modulu yok"}
    obj["guncelleme"] = time.strftime("%H:%M")
    obj["mac_sayisi"] = len(items)
    obj["tarama_tarihi"] = res.get("date")
    _banko_cache["obj"] = obj
    _banko_cache["t"] = time.time()
    return obj


_hizli_cache = {"t": 0, "obj": None}


def get_hizli(force=False):
    """Dort hizli secim: guvenilir / gol / korner / kart. 5 dk onbellek."""
    if not force and _hizli_cache["obj"] and (time.time() - _hizli_cache["t"]) < 300:
        return _hizli_cache["obj"]
    res = do_scan(None, 0, [], force=force)          # None -> bugun
    items = res.get("items") or []
    obj = banko.hizli_paket(items, 3) if banko else {"hata": "banko yok"}
    obj["guncelleme"] = time.strftime("%H:%M")
    obj["tsi_simdi"] = engine.tr_simdi()
    obj["tarama_tarihi"] = res.get("date")
    _hizli_cache["obj"] = obj
    _hizli_cache["t"] = time.time()
    return obj


# ============================================================ CANLI TAKIP DONGUSU
#  90 dakika boyunca canli maclari izler, tempo/gol sinyali bildirir.
TAKIP_ARALIK = int(os.environ.get("CANLI_TAKIP_SN", "120"))   # 2 dakika
TEMPO_MAKS = int(os.environ.get("TEMPO_MAKS", "80"))          # kac canli mac islenir
TEMPO_GOSTER = int(os.environ.get("TEMPO_GOSTER", "80"))      # kaci tarayiciya gonderilir (HEPSI)
_takip_durum = {"son": 0, "tur": 0, "hata": None, "gonderilen": 0}


def _satir_hesapla(m):
    """Tek canli mac -> istatistik + tempo. Paralel cagrilir."""
    # "DUNYA"/Mackolik/Sahadan maclarinin tek-lig slug'i yok -> mac ici
    # istatistik alinamaz. ANCAK artik tahmin motoru devreye giriyor:
    # skor + dakika + takim gucu ile yuzde uretiliyor (kaynak="tahmin").
    if not m.get("slug"):
        row = dict(m)
        row["istatistik_yok"] = True
        row["tempo"] = None
        if canli_tempo:
            try:
                # DIKKAT (tur 44): burada tahmin_hesapla DEGIL karma_hesapla
                # kullanilir. tahmin_hesapla "kaynak" alani uretmiyor ve
                # baski motoru kaynak=="olcum" kontrolu yapiyor.
                if hasattr(canli_tempo, "karma_hesapla"):
                    row["tempo"] = canli_tempo.karma_hesapla(row, engine)
                else:
                    row["tempo"] = canli_tempo.tahmin_hesapla(row, engine)
            except Exception as e:
                row["tempo_hata"] = str(e)[:80]
        # GOL BASKISI (tur 44) — slug'siz satirlar da puan ALIR
        if baski_motoru:
            try:
                row["baski"] = baski_motoru.baski_puani(
                    row, row.get("tempo"), mac_id=row.get("id"))
                if row.get("tempo"):
                    baski_motoru.goruntu_kaydet(row.get("id"), row["tempo"])
            except Exception as e:
                row["baski_hata"] = str(e)[:80]
        return row
    try:
        st = live.mac_istatistigi(m["id"], m["slug"])
    except Exception:
        st = {}
    row = dict(m)
    if st.get("var"):
        row["korner"] = dict(ev=st["home"].get("korner", 0),
                             dep=st["away"].get("korner", 0),
                             toplam=(st.get("toplam") or {}).get("korner", 0))
        row["kart"] = dict(
            sari=(st["home"].get("sari", 0) or 0) + (st["away"].get("sari", 0) or 0),
            kirmizi=(st["home"].get("kirmizi", 0) or 0) + (st["away"].get("kirmizi", 0) or 0))
        row["sut"] = dict(ev=st["home"].get("sut", 0), dep=st["away"].get("sut", 0))
        row["isabetli_sut"] = dict(ev=st["home"].get("isabetli_sut", 0),
                                   dep=st["away"].get("isabetli_sut", 0))
        row["hakimiyet"] = dict(ev=st["home"].get("hakimiyet"),
                                dep=st["away"].get("hakimiyet"))
    row["tempo"] = None
    if canli_tempo:
        try:
            # ONCE olcum (mac ici istatistik varsa), YOKSA tahmin.
            # Istatistiksiz maclar da yuzde alir; "kaynak" alani hangisi
            # oldugunu soyler ve arayuz bunu acikca yazar.
            if hasattr(canli_tempo, "karma_hesapla"):
                row["tempo"] = canli_tempo.karma_hesapla(row, engine)
            else:
                row["tempo"] = canli_tempo.tempo_hesapla(row)
        except Exception as e:
            row["tempo_hata"] = str(e)[:80]
    # GOL BASKISI (tur 44): 0-100 puan + seviye + guven
    if baski_motoru:
        try:
            row["baski"] = baski_motoru.baski_puani(row, row.get("tempo"), mac_id=row.get("id"))
            # anlik goruntu kaydet (ivme olcumu icin)
            if row.get("tempo"):
                baski_motoru.goruntu_kaydet(row.get("id"), row["tempo"])
        except Exception as e:
            row["baski_hata"] = str(e)[:80]

    # ONEMLI: tempo hesaplanamasa bile MAC LISTEDE KALIR.
    # Onceden `return row if row.get("tempo") else None` vardi -> tempo
    # uretmeyen her mac sessizce siliniyordu.
    if not row.get("tempo"):
        row["istatistik_yok"] = True
    return row


TEMPO_YAKLASAN = int(os.environ.get("TEMPO_YAKLASAN", "6"))   # ilk kac yaklasan mac
YAKLASAN_DK = int(os.environ.get("YAKLASAN_DK", "180"))       # kac dk oncesinden baslar


def yakin_maclar(havuz, adet=None, pencere_dk=None):
    """Baslamak uzere olan maclar — en yakin once. Baslamis/bitmis ASLA girmez."""
    import datetime as _d
    now = _d.datetime.now(_d.timezone.utc)
    adet = adet or TEMPO_YAKLASAN
    pencere = pencere_dk or YAKLASAN_DK
    out = []
    for m in havuz:
        if m.get("state") != "pre":
            continue
        raw = m.get("_raw_date") or ""
        if not raw:
            continue
        try:
            t = _d.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            continue
        kalan = (t - now).total_seconds() / 60.0
        if kalan < 0 or kalan > pencere:      # gecmis veya cok uzak
            continue
        row = dict(m)
        row["kalan_dk"] = int(round(kalan))
        row["baslama_tsi"] = (t + _d.timedelta(hours=3)).strftime("%H:%M")
        out.append(row)
    out.sort(key=lambda x: x["kalan_dk"])
    return out[:adet]


def _saat_metni(dk):
    if dk <= 0:
        return "birazdan"
    if dk < 60:
        return f"{dk} dk sonra"
    s2, d2 = dk % 60, dk // 60
    return f"{d2} sa {s2} dk sonra" if s2 else f"{d2} saat sonra"


_CANLI_CACHE = {"t": 0, "rows": None, "oyn": 0}


def canli_tara(maks=None, force=False):
    """Canli tarama (kilitli + 45 sn onbellekli).

    BELLEK: ayni anda iki tarama = OOM. Kilit + onbellek sart.
    """
    # 45 saniyelik onbellek: kullanici sayfayi yeniledikce tam tarama yapilmasin
    if not force and _CANLI_CACHE["rows"] is not None and (time.time() - _CANLI_CACHE["t"]) < 45:
        return _CANLI_CACHE["rows"], _CANLI_CACHE["oyn"]

    # ONEMLI: canli skor, tempo modulune BAGIMLI DEGILDIR. Tempo modulu
    # yuklenemezse skorlar yine gosterilir; yalnizca "P" alani bos kalir.
    # Arka plan taramasi surerken kullaniciyi bekletme: 12 sn sonra
    # elimizdeki (bayat) veriyi don. 70 sn beklemekten iyidir.
    if not _TARAMA_KILIDI.acquire(timeout=12):
        if _CANLI_CACHE["rows"] is not None:
            return _CANLI_CACHE["rows"], _CANLI_CACHE["oyn"]
        # hic veri yoksa (soguk acilis) tarama bitene kadar bekle
        _TARAMA_KILIDI.acquire()
        try:
            _r, _o = _canli_tara_govde(maks)
        finally:
            _TARAMA_KILIDI.release()
        return _r, _o
    try:
        _r, _o = _canli_tara_govde(maks)
    finally:
        _TARAMA_KILIDI.release()
    if _r:
        _CANLI_CACHE["t"] = time.time()
        _CANLI_CACHE["rows"] = _r
        _CANLI_CACHE["oyn"] = _o
    return _r, _o


def _canli_tara_govde(maks=None):
    if not live:
        print("[canli] live modulu yok -> canli skor alinamaz", flush=True)
        return [], 0
    if not canli_tempo:
        print("[canli] UYARI: canli_tempo yok -> tempo/P hesaplanmayacak", flush=True)
    oynayan = [m for m in live.scoreboard_guns(ahead=0, behind=0)
               if m["state"] == "in"]
    # kaynak etiketi: tekrar yakalama (tur 35) saat toleransini secmek icin
    # gerekli — ESPN UTC, Mackolik TSİ verir.
    for _m in oynayan:
        _m.setdefault("kaynak", "espn")
    # EKSIK YAKALAMA (tur 34): tek-lig slug'i olmayan turnuvalar
    # (Kadin dostluk, Isvec play-off, Copa Chile...) yalnizca dunya listesinde.
    mevcut = {m["id"] for m in oynayan}
    # TARIH PENCERESI (tur 35): dun + bugun. TSİ 00:00-06:00 arasi baslayan
    # maclar (Amerika kitasi) UTC'de onceki gune duser; tek gun taramak
    # onlari tamamen kaciriyordu.
    try:
        dunya = live.dunya_tarama(ofsetler=[-1, 0])
    except TypeError:
        dunya = live.dunya_tarama()
    for m in dunya:
        if m["state"] == "in" and m["id"] not in mevcut:
            oynayan.append(m)
            mevcut.add(m["id"])
    # MACKOLIK CANLI KATMANI (tur 35): ESPN'de HIC olmayan turnuvalar
    # (Ziraat Turkiye Kupasi, Ozbekistan, Myanmar...) icin tek canli kaynak.
    try:
        import mackolik as _mk
    except Exception as e:
        _mk = None
        print("[canli] UYARI: mackolik modulu yok:", e, flush=True)
    if _mk:
        try:
            mk_liste = _mk.canli()
        except Exception as e:
            mk_liste = []
            print("[canli] mackolik cekim hatasi:", e, flush=True)
        for m in mk_liste:
            lig = m.get("lig") or m.get("lig_not") or ""
            if engine.mk_gurultu_mu(lig):
                continue
            if m["id"] in mevcut:
                continue
            if any(engine._ayni_mac_mi(m, e) for e in oynayan):
                continue
            m["div"] = engine.mk_div_bul(lig)
            oynayan.append(m)
            mevcut.add(m["id"])
    # SAHADAN CANLI KATMANI (tur 36): devre skoru + iddaa kodu + lig adi.
    # Mackolik'te olmayan bu alanlar icin ucuncu kaynak.
    try:
        import sahadan as _sh
    except Exception as e:
        _sh = None
        print("[canli] UYARI: sahadan modulu yok:", e, flush=True)
    if _sh:
        try:
            sh_liste = _sh.canli()
        except Exception as e:
            sh_liste = []
            print("[canli] sahadan cekim hatasi:", e, flush=True)
        for m in sh_liste:
            lig = m.get("lig") or m.get("lig_not") or ""
            if engine.mk_gurultu_mu(lig):
                continue
            if m["id"] in mevcut:
                continue
            # ZATEN VARSA: yeni satir ekleme, mevcut satiri ZENGINLESTIR.
            # Sahadan dakika + devre skoru + iddaa kodu verir; Mackolik/ESPN
            # bunlari vermez. Onceden eslesen mac tamamen atiliyordu ve
            # dakika alani bos kaliyordu.
            eski_m = next((e for e in oynayan if engine._ayni_mac_mi(m, e)), None)
            if eski_m is not None:
                if m.get("clock") and not eski_m.get("clock"):
                    eski_m["clock"] = m["clock"]
                    eski_m["detail"] = m["clock"]
                if m.get("sh_ht") and not eski_m.get("sh_ht"):
                    eski_m["sh_ht"] = m["sh_ht"]
                if m.get("sh_iddaa") and not eski_m.get("sh_iddaa"):
                    eski_m["sh_iddaa"] = m["sh_iddaa"]
                if m.get("lig") and not eski_m.get("lig_not"):
                    eski_m["lig_not"] = m["lig"]
                continue
            m["div"] = engine.mk_div_bul(lig) if lig else "SH"
            oynayan.append(m)
            mevcut.add(m["id"])
    islenecek = oynayan[:(maks or TEMPO_MAKS)]
    if not islenecek:
        return [], len(oynayan)
    with ThreadPoolExecutor(max_workers=min(24, max(4, len(islenecek)))) as ex:
        sonuc = list(ex.map(_satir_hesapla, islenecek))
    rows = [r for r in sonuc if r]
    # GOL BASKISINA GORE SIRALA (tur 44): once olcumlu, sonra tahmin;
    # her grup kendi icinde puana gore yuksekten dusuge.
    if baski_motoru:
        try:
            rows = baski_motoru.sirala(rows)
        except Exception:
            rows.sort(key=lambda x: -(x.get("tempo") or {}).get("p_gol", 0))
        try:
            # sinyal ac/kapat + basari kaydi
            _olaylar = baski_motoru.sinyal_isle(rows)
            if _olaylar:
                _takip_durum["baski_olay"] = len(_olaylar)
        except Exception as e:
            _takip_durum["baski_hata"] = str(e)[:80]
    else:
        rows.sort(key=lambda x: -(x.get("tempo") or {}).get("p_gol", 0))
    return rows, len(oynayan)


def canli_tur(gonder=True):
    """Bir kez tara + tempo hesapla + bildirim uret."""
    rows, oynayan = canli_tara()
    if not rows and oynayan == 0:
        return {"mac": 0, "sinyal": 0, "oynayan": 0}
    try:
        g = canli_tempo.bildirimleri_isle(rows, gonder=gonder)
    except Exception as e:
        g = []
        _takip_durum["hata"] = str(e)
    _takip_durum["son"] = time.time()
    _takip_durum["tur"] += 1
    _takip_durum["gonderilen"] += len(g)
    return {"mac": len(rows), "sinyal": len(g), "oynayan": oynayan}


# BELLEK KORUMASI (tur 41): Render ucretsiz plan 512 MB. Ayni anda iki
# canli tarama calisirsa (kullanici istegi + arka plan dongusu) surec OOM
# ile oluyor -> /api/canli 502. Tek tarama kilidi.
_TARAMA_KILIDI = threading.Lock()


def takip_dongusu():
    """Arka planda periyodik tarama.

    Baslangicta uzun bekler: acilistaki isinma + gunduz taramasi bitsin,
    sonra baslar. Aksi hâlde uc agir is ust uste biniyordu.
    """
    time.sleep(int(os.environ.get("CANLI_TAKIP_BASLANGIC", "180")))
    while True:
        try:
            # KILIT BURADA ALINMAZ. canli_tur -> canli_tara kilidi kendi alir.
            # (tur 43: disarida da alinca Lock yeniden girilemedigi icin
            #  kendini kilitliyordu -> tum /api/canli istekleri donuyordu.)
            canli_tur(gonder=True)
        except Exception as e:
            _takip_durum["hata"] = str(e)
        time.sleep(max(120, TAKIP_ARALIK))


CTYPE = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8", cache="no-store"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False, default=str))

    def _asset(self, name, cache="public, max-age=3600"):
        b = asset(name)
        if b is None:
            self._json({"error": "not found"}, 404)
            return False
        ext = os.path.splitext(name)[1].lower()
        self._send(200, b, CTYPE.get(ext, "application/octet-stream"), cache)
        return True

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        g = lambda k, d=None: (q.get(k, [d])[0] if q.get(k) else d)
        try:
            # --- statik
            # ANA SAYFA = analiz motoru (index.html) | /korner = korner sayfasi
            # Tur 32: kullanici "Analiz motorunu ilk siraya al" dedi.
            if u.path in ("/", "/analiz", "/analiz.html", "/index.html"):
                self._asset("index.html", "no-store")
                return
            # /korner TUR 33 silindi -> ana sayfaya (analiz motoru) yonlendir.
            # Eski yer imleri / PWA kisayollari kirilmasin.
            if u.path in ("/korner", "/korner.html"):
                self.send_response(302)
                self.send_header("Location", "/")
                self.send_header("Content-Length", "0")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                return
            if u.path in ("/dogrulama", "/dogrulama.html", "/rapor"):
                self._asset("dogrulama.html", "no-store")
                return
            # GOL BASKISI SAYFASI (tur 44)
            if u.path in ("/baski", "/baski.html"):
                self._asset("baski.html", "no-store")
                return
            # PIYASA SAYFASI (tur 46): ilk yari gol + 2.5 ust
            if u.path in ("/piyasa", "/piyasa.html"):
                self._asset("piyasa.html", "no-store")
                return
            if u.path == "/manifest.json":
                self._asset("manifest.json")
                return
            if u.path == "/favicon.ico":
                self._asset("icons/favicon-32.png", "public, max-age=604800")
                return
            if u.path == "/sw.js":
                self._asset("sw.js", "no-cache")
                return
            if u.path.startswith("/static/icons/"):
                self._asset("icons/" + os.path.basename(u.path), "public, max-age=86400")
                return

            # --- API
            if u.path == "/health":
                # SURUM BILGISI: push'un ise yarayip yaramadigini anlamak icin.
                # sw.js icindeki VERSION + en yeni modulun degisme zamani.
                _sv = ""
                try:
                    _sw = asset("sw.js") or b""
                    if _sw:
                        _m = re.search(rb'scouttr-v([0-9]+)', _sw)
                        _sv = _m.group(1).decode() if _m else ""
                except Exception:
                    pass
                _dosyalar = {}
                for _f in sorted(os.listdir(BASE)):
                    if _f.endswith(".py"):
                        try:
                            _dosyalar[_f] = int(os.path.getmtime(
                                os.path.join(BASE, _f)))
                        except Exception:
                            pass
                self._json({
                    "ok": True,
                    "surum": ("v" + _sv) if _sv else "?",
                    "baslangic": _BASLANGIC,
                    "python": sys.version.split()[0],
                    "moduller": _modul_durumu(),
                    "dosyalar": _dosyalar,
                })
                return
            if u.path == "/api/scan":
                leagues = [x for x in (g("leagues") or "").split(",") if x]
                force = g("force") in ("1", "true", "yes")
                self._json(do_scan(g("date") or None, int(g("top", "8")), leagues, force=force))
                return
            if u.path == "/api/dogrulama":
                # gecmis dogruluk: model mac oncesi veriyle yeniden kosar
                try:
                    gun = int(g("gun", "0") or 0)
                except Exception:
                    gun = 0
                if gun > 0:
                    self._json(dogrulama.hafta_dogrula(min(gun, 14)))
                else:
                    self._json(dogrulama.gun_dogrula(g("tarih") or "dun"))
                return
            if u.path == "/api/canli/takip":
                # takip dongusunun durumu + tarama sayaci
                if g("tara") in ("1", "true", "yes"):
                    self._json(canli_tur(gonder=False))
                    return
                bilgi = canli_tempo.sayac_bilgi() if canli_tempo else {}
                self._json(dict(
                    durum=_takip_durum,
                    aralik_sn=TAKIP_ARALIK,
                    sayac=bilgi,
                    simdi=time.time(),
                ))
                return
            if u.path == "/api/piyasa":
                # MAC ONCESI: ilk yari gol + 2.5 ust (tur 46)
                # ?gun=bugun|yarin|hafta  ?limit=N  ?min=55
                if not piyasa_motoru:
                    self._json({"items": [], "hata": "piyasa modulu yok"})
                    return
                try:
                    limit = max(1, min(400, int(g("limit", "150"))))
                except Exception:
                    limit = 150
                try:
                    min_p = float(g("min", "0"))
                except Exception:
                    min_p = 0.0
                _d = get_data()
                _fx = engine.fixtures_for(None)
                out_items = []
                for _f in _fx:
                    # YALNIZCA BASLAMAMIS maclar: piyasa mac oncesi anlamlidir
                    st = (_f.get("state") or "").lower()
                    if st in ("in", "post"):
                        continue
                    try:
                        _a = engine.analyze_fixture(_f, _d)
                    except Exception:
                        continue
                    if not _a:
                        continue
                    try:
                        _p = piyasa_motoru.piyasa_hesapla(_f, _a)
                    except Exception:
                        continue
                    if not _p:
                        continue
                    _p["id"] = _f.get("id") or ("%s|%s|%s" % (
                        _f.get("div"), _f.get("home"), _f.get("away")))
                    _p["home_logo"] = _f.get("home_logo") or ""
                    _p["away_logo"] = _f.get("away_logo") or ""
                    if max(_p["iy_gol"], _p["ust25"]) >= min_p:
                        out_items.append(_p)
                # ayni takim+lig ikilemesini at
                _gor = set()
                _temiz = []
                for _p in out_items:
                    _k = (_p.get("div"), _p.get("home"), _p.get("away"))
                    if _k in _gor:
                        continue
                    _gor.add(_k)
                    _temiz.append(_p)

                def _say(p, alan):
                    return p.get(alan) or 0.0

                iy_sirali = sorted(_temiz, key=lambda p: -_say(p, "iy_gol"))
                u_sirali = sorted(_temiz, key=lambda p: -_say(p, "ust25"))
                self._json({
                    "iy": iy_sirali[:limit],
                    "ust": u_sirali[:limit],
                    "sayi": len(_temiz),
                    "guncelleme": time.strftime("%H:%M"),
                    "esikler": {
                        "iy": [[80, "Çok güçlü"], [68, "Güçlü"], [56, "İyi"], [44, "Orta"], [0, "Düşük"]],
                        "ust": [[72, "Çok güçlü"], [62, "Güçlü"], [53, "İyi"], [44, "Orta"], [0, "Düşük"]],
                    },
                    "uyari": ("Yalnızca BAŞLAMAMIŞ maçlar. 2.5 Üst %57,7 isabet "
                              "9.308 maçtan ölçüldü; ilk yarı golleri toplam "
                              "gollerin %44,1'i."),
                })
                return
            if u.path == "/api/baski":
                # GOL BASKISI: siralanmis liste + ozet + sinyaller (tur 44)
                tam, oyn_sayi = canli_tara()
                # filtre: ?grup=olcum|tahmin|hepsi  ?limit=N  ?yari=1|2
                grup = g("grup", "hepsi")
                if grup == "olcum":
                    tam = [r for r in tam if (r.get("baski") or {}).get("olcum_var")]
                elif grup == "tahmin":
                    tam = [r for r in tam if not (r.get("baski") or {}).get("olcum_var")]
                yari = g("yari", "")
                if yari in ("1", "2"):
                    tam = [r for r in tam if str((r.get("baski") or {}).get("yari")) == yari]
                try:
                    limit = max(1, min(500, int(g("limit", "500"))))
                except Exception:
                    limit = 500
                liste = tam[:limit]
                out = {
                    "items": liste,
                    "sayi": len(liste),
                    "taranan": oyn_sayi,
                    "ozet": (baski_motoru.ozet(tam) if baski_motoru else {}),
                    "sinyaller": (baski_motoru.acik_sinyaller() if baski_motoru else []),
                    "guncelleme": time.strftime("%H:%M"),
                    "uyari": ("Gol baskısı puanı ile gerçek gol olasılığı AYRI "
                              "hesaplanır. Puan 'şu anki baskı yoğunluğu', "
                              "olasılık 'kalan maçta gol' demektir."),
                }
                self._json(out)
                return
            if u.path == "/api/basari":
                # SINYAL BASARI TAKIBI (tur 44)
                self._json({
                    "ozet": (baski_motoru.basari_ozet() if baski_motoru else {}),
                    "gecmis": (baski_motoru.sinyal_gecmisi(60) if baski_motoru else []),
                    "acik": (baski_motoru.acik_sinyaller() if baski_motoru else []),
                })
                return
            if u.path == "/api/hizli-teshis":
                # HER ADIMI AYRI OLCER: Render aginda nerede donuyoruz?
                # ?adim=espn|dunya|mackolik|sahadan|tempo|hepsi
                import datetime as _dt2
                adim = g("adim", "hepsi")
                out = {"adim": adim, "olcumler": {}}

                def _olc(ad, fn, sinir=60):
                    t0 = time.time()
                    try:
                        r = fn()
                        out["olcumler"][ad] = dict(
                            sure=round(time.time() - t0, 2), ok=True,
                            sonuc=(len(r) if hasattr(r, "__len__") else r))
                    except Exception as e:
                        out["olcumler"][ad] = dict(
                            sure=round(time.time() - t0, 2), ok=False,
                            hata=f"{type(e).__name__}: {str(e)[:80]}")

                if adim in ("espn", "hepsi") and live:
                    _olc("espn_tek_lig", lambda: live.scoreboard("eng.1", None))
                    _olc("espn_79lig", lambda: [
                        m for m in live.scoreboard_guns(ahead=0, behind=0)
                        if m.get("state") == "in"])
                if adim in ("dunya", "hepsi") and live:
                    _olc("dunya", lambda: live.dunya_tarama(ofsetler=[-1, 0]))
                if adim in ("mackolik", "hepsi"):
                    try:
                        import mackolik as _m3
                        _olc("mackolik", lambda: _m3.canli())
                    except Exception as e:
                        out["olcumler"]["mackolik"] = dict(ok=False, hata=str(e)[:80])
                if adim in ("sahadan", "hepsi"):
                    try:
                        import sahadan as _s3
                        _olc("sahadan", lambda: _s3.canli())
                    except Exception as e:
                        out["olcumler"]["sahadan"] = dict(ok=False, hata=str(e)[:80])
                if adim in ("tempo", "hepsi"):
                    _olc("canli_tara", lambda: canli_tara(force=True))
                out["toplam_sure"] = round(sum(v.get("sure", 0)
                                               for v in out["olcumler"].values()), 2)
                self._json(out)
                return
            if u.path == "/api/teshis":
                # NEDEN "0 mac" GORUYORUM? Bu uc her kaynagi tek tek dener
                # ve ne oldugunu yazar. Onceden sessiz sifir donuyordu.
                t = {"moduller": {}, "kaynaklar": {}, "canli": {}}
                import importlib as _il
                for ad in ("engine", "squads", "live", "canli_tempo",
                           "mackolik", "sahadan", "banko", "dogrulama",
                           "apifootball", "push", "telegram_bot"):
                    try:
                        _il.import_module(ad)
                        t["moduller"][ad] = True
                    except Exception as _e:
                        t["moduller"][ad] = False
                        t.setdefault("modul_hatalari", {})[ad] = str(_e)[:120]
                if live:
                    try:
                        espn = [m for m in live.scoreboard_guns(ahead=0, behind=0)
                                if m.get("state") == "in"]
                        t["kaynaklar"]["espn"] = dict(ok=True, canli=len(espn),
                                                      liste=len(live.scoreboard_guns(ahead=0, behind=0)))
                    except Exception as e:
                        t["kaynaklar"]["espn"] = dict(ok=False, hata=str(e)[:120])
                    try:
                        dz = live.dunya_tarama(ofsetler=[-1, 0])
                        t["kaynaklar"]["dunya"] = dict(
                            ok=True, toplam=len(dz),
                            canli=len([m for m in dz if m.get("state") == "in"]))
                    except Exception as e:
                        t["kaynaklar"]["dunya"] = dict(ok=False, hata=str(e)[:120])
                try:
                    import mackolik as _m2
                    t["kaynaklar"]["mackolik"] = dict(ok=True, canli=len(_m2.canli()))
                except Exception as e:
                    t["kaynaklar"]["mackolik"] = dict(ok=False, hata=str(e)[:120])
                try:
                    import sahadan as _s2
                    t["kaynaklar"]["sahadan"] = dict(ok=True, canli=len(_s2.canli()),
                                                     durum=_s2.durum())
                except Exception as e:
                    t["kaynaklar"]["sahadan"] = dict(ok=False, hata=str(e)[:120])
                try:
                    rows, oyn = canli_tara()
                    t["canli"] = dict(ok=True, oynayan=oyn, gosterilen=len(rows))
                except Exception as e:
                    t["canli"] = dict(ok=False, hata=str(e)[:160])
                self._json(t)
                return
            if u.path == "/api/canli/tempo":
                if not live or not canli_tempo:
                    self._json({"items": [], "hata": "modul yok"})
                    return
                oynayan = [m for m in live.scoreboard_guns(ahead=0, behind=0)
                           if m["state"] == "in"]
                out = []
                for m in oynayan[:20]:
                    st = live.mac_istatistigi(m["id"], m["slug"])
                    row = dict(m)
                    if st.get("var"):
                        row["korner"] = dict(
                            ev=st["home"].get("korner", 0),
                            dep=st["away"].get("korner", 0),
                            toplam=(st.get("toplam") or {}).get("korner", 0))
                        row["kart"] = dict(
                            sari=(st["home"].get("sari", 0) or 0) + (st["away"].get("sari", 0) or 0),
                            kirmizi=(st["home"].get("kirmizi", 0) or 0) + (st["away"].get("kirmizi", 0) or 0))
                        row["sut"] = dict(ev=st["home"].get("sut", 0),
                                          dep=st["away"].get("sut", 0))
                        row["isabetli_sut"] = dict(
                            ev=st["home"].get("isabetli_sut", 0),
                            dep=st["away"].get("isabetli_sut", 0))
                        row["hakimiyet"] = dict(ev=st["home"].get("hakimiyet"),
                                                dep=st["away"].get("hakimiyet"))
                    t = None
                    try:
                        t = canli_tempo.tempo_hesapla(row)
                    except Exception:
                        t = None
                    if not t:
                        continue
                    out.append(dict(
                        id=row.get("id"), div=row.get("div"),
                        home=row.get("home"), away=row.get("away"),
                        home_score=row.get("home_score"), away_score=row.get("away_score"),
                        clock=row.get("clock"), tempo=t))
                out.sort(key=lambda x: -x["tempo"]["p_gol"])
                self._json({"count": len(out), "oynayan": len(oynayan),
                            "guncelleme": time.strftime("%H:%M"), "items": out})
                return
            if u.path == "/api/fixtures":
                fx = engine.fixtures_for(g("date") or None)
                self._json({"count": len(fx), "items": [
                    dict(div=f["div"], league=f["league"], date=f["date"], time=f["time"],
                         home=f["home"], away=f["away"]) for f in fx]})
                return
            if u.path == "/api/analyze":
                data = get_data()
                fx = dict(div=g("div", "T1"), league=engine.DIVS.get(g("div", "T1"), ""),
                          date=g("date", ""), time=g("time", ""), home=g("home", ""),
                          away=g("away", ""), ref="", oh=None, od=None, oa=None,
                          o_over=None, o_under=None)
                a = engine.analyze_fixture(fx, data)
                if not a:
                    self._json({"error": "Yeterli veri yok."}, 404)
                    return
                lang = squads.LANG_BY_DIV.get(g("div", "E0"), "en")
                a["news_lang"] = lang
                a["news_home"] = engine.news(g("home", ""), 5, lang=lang)
                a["news_away"] = engine.news(g("away", ""), 5, lang=lang)
                self._json(a)
                return
            if u.path == "/api/hizli":
                force = g("force") in ("1", "true", "yes")
                self._json(get_hizli(force=force))
                return
            if u.path == "/api/banko":
                force = g("force") in ("1", "true", "yes")
                self._json(get_banko(force=force))
                return
            if u.path == "/api/canli":
                if not live:
                    self._json({"items": [], "hata": "live modulu yok"})
                    return
                if g("tum") in ("1", "true", "yes"):
                    self._json({"items": live.scoreboard_guns()})
                    return
                # SADECE su anda oynanan maclar. Bitmis mac GOSTERILMEZ.
                # TUM canli maclar PARALEL taranir, tempo hesaplanir,
                # gol olasiligina gore siralanir, ilk TEMPO_GOSTER gonderilir.
                tam, oyn_sayi = canli_tara()
                detay = tam[:TEMPO_GOSTER]
                # ---- yaklasan maclar: canli listesinin hemen altinda ----
                try:
                    havuz = live.scoreboard_guns(ahead=1, behind=1)
                    yakin = yakin_maclar(havuz)
                    for y in yakin:
                        y["kalan_metin"] = _saat_metni(y["kalan_dk"])
                        y.pop("_raw_date", None)
                except Exception:
                    yakin = []
                self._json({"items": detay, "sayi": len(detay),
                            "yaklasan": yakin, "yaklasan_sayi": len(yakin),
                            "taranan": oyn_sayi, "oynayan": oyn_sayi,
                            "islenen": len(tam), "gosterilen": len(detay),
                            "gosterim_tavani": TEMPO_GOSTER,
                            "maks_islenen": TEMPO_MAKS, "maks_gosterilen": TEMPO_GOSTER,
                            "biten": 0, "guncelleme": time.strftime("%H:%M")})
                return
            if u.path == "/api/baglam":
                home, away, div = g("home", ""), g("away", ""), g("div", "E0")
                try:
                    brief = squads.match_briefing(home, away, div)
                except Exception:
                    brief = {"injuries": {}, "opinion": {}}
                # haber başlıklarını topla
                basliklar = []
                for side in ("home", "away"):
                    for it in (brief.get("opinion", {}).get(side) or [])[:12]:
                        t = it.get("title") or it.get("baslik") or ""
                        if t:
                            basliklar.append(dict(t=t, side=side, link=it.get("link") or "",
                                                  when=it.get("published") or it.get("when") or ""))
                # bağlam sinyalleri
                siny_h = engine.baglam_tara([b["t"] for b in basliklar if b["side"] == "home"], home)
                siny_a = engine.baglam_tara([b["t"] for b in basliklar if b["side"] == "away"], away)
                sk_h, sev_h = engine.baglam_skoru(siny_h)
                sk_a, sev_a = engine.baglam_skoru(siny_a)
                # sakatlık
                inj = brief.get("injuries") or {}
                def _inj(x):
                    if not x or not x.get("available"):
                        return dict(available=False, count=0, players=[], note=(x or {}).get("note", ""))
                    return dict(available=True, count=x.get("count", 0),
                                players=(x.get("players") or [])[:8], note="")
                self._json(dict(
                    home=home, away=away, div=div,
                    sinyaller=dict(home=siny_h, away=siny_a),
                    risk=dict(home=dict(skor=sk_h, seviye=sev_h),
                              away=dict(skor=sk_a, seviye=sev_a)),
                    sakatlik=dict(home=_inj(inj.get("home")), away=_inj(inj.get("away"))),
                    haberler=basliklar[:14],
                    haber_sayisi=len(basliklar),
                    not_="Haber basliklari analiz motoruna GIRMEZ; burada baglam olarak gosterilir.",
                ))
                return
            if u.path == "/api/briefing":
                home, away, div = g("home", ""), g("away", ""), g("div", "E0")
                brief = squads.match_briefing(home, away, div)
                if apifootball and apifootball.enabled():
                    for side, team in (("home", home), ("away", away)):
                        try:
                            ai = apifootball.injuries(team, div)
                        except Exception:
                            continue
                        if ai.get("available") and ai.get("players"):
                            brief["injuries"][side] = {
                                "source": "API-Football", "available": True,
                                "count": ai["count"], "players": ai["players"],
                                "note": "", "team": team}
                brief["apifootball"] = bool(apifootball and apifootball.enabled())
                self._json(brief)
                return
            if u.path == "/api/news":
                self._json({"items": engine.news(g("team", ""), int(g("limit", "8")))})
                return
            if u.path == "/api/leagues":
                self._json({"items": [{"code": k, "name": v} for k, v in engine.DIVS.items()]})
                return
            if u.path == "/api/push/key":
                self._json({"key": push.public_key() if push else None,
                            "enabled": bool(push and push.public_key())})
                return
            if u.path == "/api/push/count":
                self._json({"count": len(push.subscribers()) if push else 0})
                return
            if u.path == "/api/push/test":
                self._json(push.broadcast("ScoutTR test", "Bildirimler calisiyor", "/") if push else {"ok": False})
                return
            if u.path == "/api/status":
                quota = None
                if apifootball and apifootball.enabled():
                    try:
                        quota = apifootball.quota()
                    except Exception as e:
                        quota = {"error": str(e)}
                self._json({
                    "apifootball": bool(apifootball and apifootball.enabled()), "quota": quota,
                    "push": {"enabled": bool(push and push.public_key()),
                             "subscribers": len(push.subscribers()) if push else 0},
                    "telegram": bool(telegram_bot and telegram_bot.enabled()),
                    "telegram_chat": bool(os.environ.get("TELEGRAM_CHAT")),
                    "version": "allinone-1"})
                return
            if u.path == "/api/telegram/report":
                if not (telegram_bot and telegram_bot.enabled()):
                    self._json({"ok": False, "error": "TELEGRAM_TOKEN yok"}, 400)
                    return
                txt = telegram_bot.build_report(g("date") or None, int(g("top", "5")))
                self._json(telegram_bot.send(txt) if g("send") == "1" else {"ok": True, "preview": txt})
                return
            self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": f"{type(e).__name__}: {e}"}, 500)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        try:
            n = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(n) or b"{}")
            if u.path == "/api/push/subscribe":
                self._json(push.subscribe(body) if push else {"ok": False})
                return
            if u.path == "/api/push/unsubscribe":
                self._json(push.unsubscribe(body.get("endpoint", "")) if push else {"ok": False})
                return
            if u.path == "/api/evaluate":
                self._json(engine.evaluate_pick(body.get("home", ""), body.get("away", ""),
                                                body.get("div", "T1"), body.get("pick", ""), get_data()))
                return
            self._json({"error": "not found"}, 404)
        except Exception as e:
            self._json({"error": f"{type(e).__name__}: {e}"}, 500)


if __name__ == "__main__":
    try:
        threading.Thread(target=_warm_, args=(True,), daemon=True).start()
    except Exception:
        pass
    # 90 dakika boyunca canli takip (arka plan)
    if os.environ.get("CANLI_TAKIP", "1") != "0":
        try:
            threading.Thread(target=takip_dongusu, daemon=True).start()
        except Exception:
            pass
    port = int(os.environ.get("PORT", "8000"))
    print(f"ScoutTR (all-in-one) -> http://0.0.0.0:{port}")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
'''


def build():
    emb = collect()
    js = json.dumps(emb)
    out = HEADER.replace("__EMBEDDED__", js)
    path = os.path.join(BASE, "allinone.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(out)
    kb = os.path.getsize(path) / 1024
    print(f"[OK] {path}  ({kb:.0f} KB, {len(emb)} gomulu varlik)")

    # requirements
    req = os.path.join(BASE, "requirements.txt")
    with open(req, "w") as f:
        f.write("beautifulsoup4\npywebpush\ncryptography\n")
    print(f"[OK] {req}")

    # render.yaml
    ry = os.path.join(BASE, "render.yaml")
    with open(ry, "w") as f:
        f.write("""services:
  - type: web
    name: scouttr
    runtime: python
    plan: free
    buildCommand: pip install -r requirements.txt
    startCommand: python allinone.py
    envVars:
      - key: PYTHON_VERSION
        value: "3.11.0"
""")
    print(f"[OK] {ry}")
    return path


if __name__ == "__main__":
    build()
