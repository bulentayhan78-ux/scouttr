"""
ScoutTR · CANLI TEMPO MOTORU
----------------------------
Oynanan maçın istatistiklerinden (şut, isabetli şut, korner, hakimiyet,
dakika, skor, kırmızı kart) "maçın temposunu" hesaplar ve
KALAN DAKİKALARDA GOL OLMA OLASILIĞINI tahmin eder.

Yöntem:
  1. Şu ana kadarki üretim hızı (örn. dakika başına şut) hesaplanır.
  2. Bu hız, ligin normal hızına bölünür -> TEMPO katsayısı (1.00 = normal).
  3. Kalan dakika × tempo × skor durumu düzeltmesi = beklenen ek gol (λ).
  4. P(gol olur) = 1 − e^(−λ)   (Poisson)

Hiçbir sayı %100 değildir; bunlar sinyaldir, garanti değil.
"""

import math
import time

# ---------------------------------------------------------------- lig normali
# OLÇULMÜŞ DEĞERLER (tur 31). Kaynak: 9.308 maç, football-data 25/26 + 26/27.
# Kritik: gol dağılımı 90 dakikaya DÜZ DEĞİL. 2. yarı %27 daha gollü.
#   1. yarı: 11.445 gol / 9.308 maç = 1,23 gol  -> dakika başı 0,02733
#   2. yarı: 14.501 gol / 9.308 maç = 1,56 gol  -> dakika başı 0,03463
GOL_HIZ_1Y = 1.23 / 45.0      # gol / dakika (0-45)
GOL_HIZ_2Y = 1.56 / 45.0      # gol / dakika (45-90)

# Devre arası skor farkına göre 2. yarı düzeltmesi — ÖLÇÜLDÜ, neredeyse düz.
# Eski kod 2 fark->0.95, 3+ fark->0.82 diyordu; gerçek 1.02 ve 0.95.
# Yani "maç koptu" varsayımı YANLIŞ: takımlar fark ne olursa olsun gol atıyor.
SKOR_CARpan_2Y = {0: 0.97, 1: 1.02, 2: 1.02, 3: 0.95}
SKOR_CARpan_2Y_VARSAYILAN = 0.95

# 1. yarı içi: gol hızı sabit kabul edilir (ölçüm: 0-45 düz).
# İkinci yarı başlarken skor düzeltmesi devreye girer.

# Bir futbol maçında 90 dakikada ortalama üretim (tempo bileşenleri için).
BAZ = dict(
    sut=25.0,        # toplam şut / 90 dk
    isabetli=8.5,    # isabetli şut / 90 dk
    korner=10.2,     # korner / 90 dk
    gol=2.70,        # gol / 90 dk
)

# Ağırlıklar: golü en iyi açıklayan isabetli şut, sonra şut ve korner
AGIRLIK = dict(isabetli=0.45, sut=0.30, korner=0.20, gol=0.05)


def _f(x, d=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return d


def gol_hizi(dk):
    """Verilen dakikadaki anlık gol hızı (gol/dakika). ÖLÇÜLMÜŞ."""
    return GOL_HIZ_1Y if dk <= 45 else GOL_HIZ_2Y


def _skor_carpan_olculen(dk, hs, as_):
    """2. yarıda skor farkına göre ölçülmüş düzeltme (1. yarıda 1.00)."""
    if dk <= 45:
        return 1.0
    fark = abs(int(hs) - int(as_))
    return SKOR_CARpan_2Y.get(fark, SKOR_CARpan_2Y_VARSAYILAN)


def lam_kalan_hesapla(dk, tempo=1.0, hs=0, as_=0, kirmizi=0):
    """Kalan dakikalarda beklenen gol (λ). ÖLÇÜLMÜŞ gol hızlarıyla.

    dakika 45'i geçiyorsa 1. ve 2. yarı ayrı ayrı toplanır.
    """
    dk = max(0, min(120, int(dk)))
    # UZATMA (kupa maclari): 90-120 arasi. Gol hizi 2. yari ile ayni kabul
    # edilir (~3.12 gol/90dk). Onceden dk 90'a kirpiliyordu -> 120. dakikada
    # kalan 0 cikip tum yuzdeler bos donuyordu.
    if dk >= 90:
        # 90' dahil: mac "in" ama 90 tamamlanmis -> uzatma payi birak.
        # Aksi halde kalan=0 olup tum yuzdeler bos donuyordu (canlida goruldu).
        lam_uz = GOL_HIZ_2Y * max(1, 120 - dk) * _skor_carpan_olculen(90, hs, as_)
        return max(0.01, min(4.5, lam_uz))
    lam = 0.0
    if dk < 45:
        lam += GOL_HIZ_1Y * (45 - dk) * 1.0
        lam += GOL_HIZ_2Y * 45 * _skor_carpan_olculen(60, hs, as_) * 0.0
        # 2. yarı tamamı: skor düzeltmesi devre arası skoruna göre ama
        # elimizde şu anki skor var; ileride değişebilir -> 1.00 kabul
        lam += GOL_HIZ_2Y * 45
    else:
        lam += GOL_HIZ_2Y * (90 - dk) * _skor_carpan_olculen(dk, hs, as_)
    lam *= max(0.25, min(3.0, tempo))
    if kirmizi >= 1:
        lam *= (1.0 + 0.10 * min(kirmizi, 2))
    return max(0.01, min(4.5, lam))


def _saatten_dakika(mac):
    """Baslama saatinden gecen dakika (TSI). Saat yoksa None."""
    try:
        import datetime as _d
        hm = str(mac.get("time") or "").strip()
        if ":" not in hm:
            return None
        hh, mm = hm.split(":")[:2]
        bas = _d.datetime.strptime(f"{int(hh):02d}:{int(mm):02d}", "%H:%M")
        simdi = _d.datetime.now()
        dk = (simdi - simdi.replace(hour=bas.hour, minute=bas.minute,
                                    second=0, microsecond=0)).total_seconds() / 60.0
        dk = int(dk)
        # devre arasi (15 dk) dusulur; makul aralik disindaysa guvenmeyiz
        if dk > 45:
            dk -= 15
        if dk <= 0 or dk > 120:
            return None
        return dk
    except Exception:
        return None


def dakika_oku(mac):
    """'59'' / '60' / '90+3'' -> dakika (int). Bulunamazsa None."""
    clk = str(mac.get("clock") or "").strip().replace("'", "")
    if not clk:
        # detail alanından dene: "59'" / "HT" / "90'+3'"
        clk = str(mac.get("detail") or "").strip().replace("'", "")
    clk = clk.replace("+", " ").split()
    if not clk:
        # CLOCK YOK (tur 42): bazi kaynaklar (Mackolik) state="in" verip
        # dakikayi bos birakiyor. Baslama saatinden turet — UYDURMA DEGIL,
        # mac gercekten basladi, sadece dakika bildirilmemis.
        d = _saatten_dakika(mac)
        if d:
            mac["dakika_tahmini"] = True     # arayuzde "~" ile gosterilir
        return d
    try:
        d = int(clk[0])
    except ValueError:
        return None
    if d <= 0:
        return None
    # UZATMA: 90-120 arasi gercek dakikadir, kirpilmaz. Onceden 90'a
    # kirpiliyordu -> 120. dakikada "kalan 0" -> tum yuzdeler bos donuyordu.
    if d > 120:
        d = 120
    return d


def _sinirla3(p_ev, p_ber, p_dep):
    """Olasiliklari %1 - %97 araligina sikistir, toplami 100'e geri getir.

    NEDEN: 76. dakikada 4-0 onde olan takim icin ham Poisson %99.99 verir.
    Ekranda "%100" yazmak KESINLIK iddiasidir — yasak. Ust sinir %97.
    """
    p_ev = max(1.0, min(97.0, p_ev))
    p_ber = max(1.0, min(97.0, p_ber))
    p_dep = max(1.0, min(97.0, p_dep))
    t = p_ev + p_ber + p_dep
    if t <= 0:
        return 33.3, 33.3, 33.3
    # toplami 100'e normalize et, sonra tekrar sinirla (iki tur yeter)
    for _ in range(2):
        p_ev, p_ber, p_dep = p_ev / t * 100, p_ber / t * 100, p_dep / t * 100
        p_ev = max(1.0, min(97.0, p_ev))
        p_ber = max(1.0, min(97.0, p_ber))
        p_dep = max(1.0, min(97.0, p_dep))
        t = p_ev + p_ber + p_dep
        if t <= 0:
            return 33.3, 33.3, 33.3
    return p_ev, p_ber, p_dep


def _toplam_dakika(mac):
    """Macin normal suresi: lig maci 90, uzatma varsa 120."""
    dk = dakika_oku(mac)
    if dk is None:
        return None, None
    # 90'dan buyuk dakika = uzatma (kupa maclari)
    if dk > 90:
        return dk, 120
    return dk, 90


def tempo_hesapla(mac):
    """
    Döner: dict(tempo, bilesen, lam_kalan, p_gol, sinyal, ...) veya None
    """
    dk = dakika_oku(mac)
    if dk is None:
        return None

    sut = mac.get("sut") or {}
    kor = mac.get("korner") or {}
    hak = mac.get("hakimiyet") or {}
    kart = mac.get("kart") or {}

    s_top = _f(sut.get("ev")) + _f(sut.get("dep"))
    k_top = _f(kor.get("toplam")) or (_f(kor.get("ev")) + _f(kor.get("dep")))
    hs = _f(mac.get("home_score"))
    as_ = _f(mac.get("away_score"))
    g_top = hs + as_
    kirmizi = _f(kart.get("kirmizi"))

    # isabetli şut yoksa şutun ~%34'ü varsayılır (lig ortalaması oranı)
    isabetli = mac.get("isabetli_sut")
    if isinstance(isabetli, dict):
        i_top = _f(isabetli.get("ev")) + _f(isabetli.get("dep"))
    elif isabetli is not None:
        i_top = _f(isabetli)
    else:
        i_top = s_top * (BAZ["isabetli"] / BAZ["sut"])

    # --- 1) tempoyu bileşen bazında ölç
    #     oran = (şu ana kadar üretilen / geçen dakika) / (lig normali / 90)
    bilesen = {}
    for anahtar, deger in (("isabetli", i_top), ("sut", s_top),
                           ("korner", k_top), ("gol", g_top)):
        normal_hiz = BAZ[anahtar] / 90.0
        gercek_hiz = deger / dk if dk else 0.0
        bilesen[anahtar] = round(gercek_hiz / normal_hiz, 2) if normal_hiz else 1.0

    tempo = sum(bilesen[k] * AGIRLIK[k] for k in AGIRLIK)
    tempo = max(0.25, min(3.0, tempo))          # uç değerleri kes

    # --- 2) skor durumu düzeltmesi — ÖLÇÜLMÜŞ (9.308 maç)
    fark = abs(int(hs) - int(as_))
    skor_carpan = _skor_carpan_olculen(dk, hs, as_)
    if dk <= 45:
        skor_not = "ilk yarı — skor düzeltmesi yok"
    elif fark == 0:
        skor_not = "beraberlik — iki takım da risk alabilir"
    elif fark == 1:
        skor_not = "1 fark — geride kalan baskı kurar"
    elif fark == 2:
        skor_not = "2 fark — maç kopmuş sayılmaz, gol sürüyor"
    else:
        skor_not = "3+ fark — tempo hafif düşer"

    if kirmizi >= 1:
        skor_not += f" · {int(kirmizi)} kırmızı kart"

    # --- 3) kalan dakika
    # 90' tamamlanmis ama state hala "in" -> uzatma payi (tur 42)
    _bitis = 120 if dk >= 90 else 90
    kalan = max(0, _bitis - dk)
    if kalan <= 0:
        return None

    # --- 4) beklenen ek gol (λ) — ÖLÇÜLMÜŞ gol hızlarıyla
    #   Eski kod: (2.70/90) her dakika için DÜZ varsayıyordu -> 20. dakikada
    #   olasılığı şişiriyor, 75+ dakikada eksik gösteriyordu. Artık 1. yarı
    #   ve 2. yarı ayrı hızlarla hesaplanıyor.
    lam_kalan = lam_kalan_hesapla(dk, tempo, hs, as_, kirmizi)
    p_gol = 1.0 - math.exp(-lam_kalan)

    # BAZ: ayni dakikadaki NORMAL bir mac (tempo 1.00) ne verir?
    lam_baz = lam_kalan_hesapla(dk, 1.0, hs, as_, kirmizi)
    p_baz = 1.0 - math.exp(-lam_baz)
    p_fark = (p_gol - p_baz) * 100.0

    # --- 5) sinyal seviyesi
    #  ONEMLI: sinyal yalnizca tempoya bagli olamaz. 85. dakikada tempo yuksek
    #  olsa bile gol atacak dakika kalmamistir. Bu yuzden KARAR ASAMASI
    #  gol olasiligina (p_gol) ve kalan dakikaya baglidir; tempo aciklayicidir.
    pg = p_gol * 100.0

    # --- KARAR: YAKIN VADE (onumuzdeki 15 dk), tempoya TEK BASINA bakilmaz.
    #  ESKI HATA (tur 38): sinyal ham tempoya bakiyordu. 3. dakikada tek korner
    #  = tempo 0.59 -> "GOL ZOR" derken gol olasiligi %79.7 cikiyordu; kart
    #  kendisiyle celisiyordu. Artik iki mod da ayni karar mantigini kullaniyor:
    #  p_15 (yakin vade) + erken mac korumasi. Tempo yalnizca aciklayici.
    lam_15 = lam_kalan_hesapla(min(_bitis - 1, dk + 15), 1.0, hs, as_, kirmizi)
    lam_15 = max(0.0, lam_15 - lam_kalan) if lam_15 > lam_kalan else lam_kalan * (15.0 / max(1, kalan))
    lam_15 = max(0.02, min(lam_kalan, lam_15)) * max(0.25, min(3.0, tempo))
    p_15o = (1.0 - math.exp(-lam_15)) * 100.0

    if kalan <= 8:
        sinyal, seviye, renk = "MAÇ BİTİYOR", "normal", "dim"
        yorum = "Kalan dakika yok denecek kadar az; gol ihtimali düşük."
    elif dk < 10:
        sinyal, seviye, renk = "MAÇ YENİ BAŞLADI", "normal", "dim"
        yorum = (f"Henüz erken; tempo {tempo:.2f}× ölçüldü ama 10. dakikadan "
                 "önce sinyal verilmez.")
    elif p_15o >= 55:
        sinyal, seviye, renk = "GOL YAKIN", "yuksek", "acc"
        yorum = (f"Önümüzdeki 15 dakikada gol olasılığı %{p_15o:.0f}. "
                 f"Tempo {tempo:.2f}×, kalan {kalan} dakika.")
    elif p_15o >= 42:
        sinyal, seviye, renk = "GOL OLABİLİR", "orta", "warn"
        yorum = f"Önümüzdeki 15 dakikada gol olasılığı %{p_15o:.0f}. Tempo {tempo:.2f}×."
    elif p_15o >= 28:
        sinyal, seviye, renk = "NORMAL", "normal", "dim"
        yorum = f"Gol beklentisi olağan (15 dk %{p_15o:.0f}). Tempo {tempo:.2f}×."
    else:
        sinyal, seviye, renk = "GOL ZOR", "dusuk", "bad"
        yorum = f"Yakın vadede gol beklentisi düşük (15 dk %{p_15o:.0f}). Tempo {tempo:.2f}×."

    # --- 6) kim atar (hakimiyet + şut payı)
    h_ik = _f(hak.get("ev"), 50.0)
    a_ik = _f(hak.get("dep"), 50.0)
    if h_ik + a_ik <= 0:
        h_ik, a_ik = 50.0, 50.0
    # şut payı hakimiyetin önüne geçer, ikisini harmanla
    if s_top > 0:
        h_sut = _f(sut.get("ev")) / s_top * 100.0
        a_sut = 100.0 - h_sut
        h_pay = 0.6 * h_sut + 0.4 * h_ik
    else:
        h_pay = h_ik
    h_pay = max(5.0, min(95.0, h_pay))

    # --- 7) tahmini final gol sayısı
    tahmini_final = g_top + lam_kalan

    return dict(
        dakika=dk,
        kalan=kalan,
        tempo=round(tempo, 2),
        bilesen=bilesen,
        skor_carpan=round(skor_carpan, 2),
        skor_not=skor_not,
        gol=dict(ev=int(hs), dep=int(as_), toplam=int(g_top)),
        sut=dict(ev=int(_f(sut.get("ev"))), dep=int(_f(sut.get("dep"))), toplam=int(s_top)),
        isabetli=int(round(i_top)),
        korner=int(round(k_top)),
        kirmizi=int(kirmizi),
        hakimiyet=dict(ev=round(h_ik, 1), dep=round(a_ik, 1)),
        lam_kalan=round(lam_kalan, 2),
        tahmini_final=round(tahmini_final, 1),
        p_gol=round(p_gol * 100, 1),
        p_baz=round(p_baz * 100, 1),
        gol_hiz=round(gol_hizi(dk) * 90.0, 2),   # bu yarının 90 dk'lik gol hızı
        yari=("1. yarı" if dk <= 45 else ("uzatma" if dk > 90 else "2. yarı")),
        p_fark=round(p_fark, 1),
        sinyal=sinyal,
        seviye=seviye,
        renk=renk,
        yorum=yorum,
        ev_pay=round(h_pay, 1),
        dep_pay=round(100 - h_pay, 1),
        p_15=round(p_15o, 1),
        lam_15=round(lam_15, 2),
        guc_gercek=True,
    )


# ============================================================ TAKIP MOTORU
#  90 dakika boyunca canli maclari izler, tempo yukselince / gol sinyali
#  gelince bildirim uretir. Ayni mac icin ayni sinyal tekrar bildirilmez.
import os, json, time

TAKIP_DOSYA = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "cache", "canli_takip.json")

# Bildirim esikleri
ESIK_GOL = 60.0        # P(gol) bu degeri gecerse "gol sinyali"
ESIK_TEMPO = 1.45      # tempo bu degeri gecerse "tempo patlamasi"
ARALIK = 240           # saniye — ayni mac icin yeni bildirim en erken 4 dk sonra
SAKLAMA = 6 * 3600     # 6 saatten eski kayitlari temizle


def _yukle():
    try:
        with open(TAKIP_DOSYA, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return dict(maclar={}, son={}, sayac={})


def _kaydet(d):
    try:
        os.makedirs(os.path.dirname(TAKIP_DOSYA), exist_ok=True)
        with open(TAKIP_DOSYA, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


def _temizle(d):
    now = time.time()
    for k in list(d.get("sayac", {})):
        if now - (d["sayac"][k].get("t") or 0) > SAKLAMA:
            d["sayac"].pop(k, None)
    for k in list(d.get("son", {})):
        if now - (d["son"].get(k) or 0) > SAKLAMA:
            d["son"].pop(k, None)
    return d


def bildirim_uret(row, onceki=None):
    """
    Bir canli mac icin bildirim metni gerekiyorsa dondurur, yoksa None.
    Dönen: dict(baslik, metin, tur, anahtar)
    """
    t = row.get("tempo")
    if not t:
        return None
    pg = t.get("p_gol") or 0
    tempo = t.get("tempo") or 0
    mac = f"{row.get('home')} - {row.get('away')}"

    # 1) GOL SINYALI — panel sayaciyla AYNI olcut: seviye == yuksek
    if t.get("seviye") == "yuksek":
        return dict(
            tur="gol",
            baslik=f"🔥 GOL SİNYALİ · %{pg}",
            metin=(f"{mac}\n{t.get('gol',{}).get('ev')}-{t.get('gol',{}).get('dep')}"
                   f" · {t.get('dakika')}'\n"
                   f"Tempo {tempo}× · beklenen {t.get('lam_kalan')} gol\n"
                   f"Golü atması beklenen: {row.get('home')} %{t.get('ev_pay')} · "
                   f"{row.get('away')} %{t.get('dep_pay')}"),
            anahtar=f"{row.get('id')}:gol",
        )

    # 2) TEMPO PATLAMASI (gol olasiligi henuz esigi gecmemis ama tempo firlamis)
    if tempo >= ESIK_TEMPO and pg >= 40:
        return dict(
            tur="tempo",
            baslik=f"📈 TEMPO YÜKSELDİ · {tempo}×",
            metin=(f"{mac}\n{t.get('gol',{}).get('ev')}-{t.get('gol',{}).get('dep')}"
                   f" · {t.get('dakika')}'\n"
                   f"Gol ihtimali %{pg} · kalan {t.get('kalan')} dk\n"
                   f"Şut {t.get('sut',{}).get('ev')}-{t.get('sut',{}).get('dep')}"
                   f" · korner {t.get('korner')}"),
            anahtar=f"{row.get('id')}:tempo",
        )
    return None


BAR = {"gol": 0, "tempo": 0}


def bildirimleri_isle(rows, gonder=True):
    """
    rows: tempo hesaplanmis canli mac listesi.
    Döner: bu turda gonderilen bildirimler (liste).
    """
    d = _temizle(_yukle())
    simdi = time.time()
    gonderilen = []

    # sayac: bugun kac canli mac tarandi
    sayac = d.setdefault("sayac", {})
    sayac["son_tarama"] = dict(t=simdi, mac=len(rows))

    # barometre: bu turda esigi gecen maclarin sayisi (bildirim gitmese de)
    BAR["gol"] = sum(1 for r in rows if (r.get("tempo") or {}).get("seviye") == "yuksek")
    BAR["tempo"] = sum(1 for r in rows if ((r.get("tempo") or {}).get("tempo", 0) >= ESIK_TEMPO
                                           and (r.get("tempo") or {}).get("p_gol", 0) >= 40))

    for row in rows:
        b = bildirim_uret(row)
        if not b:
            continue
        key = b["anahtar"]
        son = d.get("son", {}).get(key) or 0
        if simdi - son < ARALIK:          # ayni sinyal tekrar gitmesin
            continue
        d.setdefault("son", {})[key] = simdi
        gonderilen.append(b)

        if not gonder:
            continue
        try:
            if os.environ.get("SCOUTTR_PUSH", "1") != "0":
                import push
                push.broadcast(b["baslik"], b["metin"], url="/analiz",
                               tag="canli-" + key.replace(":", "-"))
        except Exception:
            pass
        try:
            if os.environ.get("SCOUTTR_TELEGRAM", "1") != "0":
                import telegram_bot
                if telegram_bot.enabled():
                    telegram_bot.send(
                        f"<b>{b['baslik']}</b>\n{b['metin']}\n\n"
                        f"<i>ScoutTR · canlı tempo</i>")
        except Exception:
            pass

    # tarama gecmisi (son 60 kayit)
    gec = d.setdefault("gecmis", [])
    gec.append(dict(t=simdi, mac=len(rows),
                    sinyal=[x["baslik"] for x in gonderilen],
                    sinyal_sayi=len(gonderilen),
                    gol_sin=BAR["gol"], tempo_sin=BAR["tempo"]))
    d["gecmis"] = gec[-60:]

    _kaydet(d)
    return gonderilen


def sayac_bilgi():
    """Panelde gostermek icin: son taramada kac canli mac, kac bildirim."""
    d = _temizle(_yukle())
    sc = d.get("sayac", {}).get("son_tarama") or {}
    return dict(
        son_tarama_t=sc.get("t"),
        son_tarama_mac=sc.get("mac", 0),
        toplam_sinyal=len(d.get("son", {})),
        gecmis=d.get("gecmis", [])[-12:],
        tur_sayisi=len(d.get("gecmis", [])),
    )


def zenginlestir(items):
    """api/canli listesine 'tempo' alanı ekler."""
    for m in items:
        try:
            t = tempo_hesapla(m)
        except Exception:
            t = None
        if t:
            m["tempo"] = t
    return items


if __name__ == "__main__":
    import json, sys
    sys.path.insert(0, "/home/user/scout")
    import live
    maclar = live.canli_maclar()
    print(f"canlı maç: {len(maclar)}")
    for m in maclar[:8]:
        st = live.mac_istatistigi(m["id"], m["slug"])
        row = dict(m)
        if st.get("var"):
            row["korner"] = dict(ev=st["home"].get("korner", 0),
                                 dep=st["away"].get("korner", 0),
                                 toplam=(st.get("toplam") or {}).get("korner", 0))
            row["sut"] = dict(ev=st["home"].get("sut", 0), dep=st["away"].get("sut", 0))
            row["hakimiyet"] = dict(ev=st["home"].get("hakimiyet"),
                                    dep=st["away"].get("hakimiyet"))
        t = tempo_hesapla(row)
        print(f"  {m['home']} - {m['away']}  {m.get('clock')}")
        if t:
            print(f"     tempo {t['tempo']} | λ {t['lam_kalan']} | P(gol) %{t['p_gol']} | {t['sinyal']}")
        else:
            print("     hesaplanamadı")


# ============================================================ TAHMIN (istatistiksiz)
#  SORUN (tur 37): Mackolik/Sahadan maclarinda mac ici istatistik (sut, korner,
#  hakimiyet) YOK. Bu yuzden tempo_hesapla() None donuyor ve kart hic
#  cizilmiyordu -> kullanici "yuzde goremiyorum" dedi. Oysa skor + dakika +
#  takim gucu ile de anlamli olasilik uretilebilir.
#
#  Bu fonksiyon istatistiksiz calisir: "tempo" alanina tahmini bir deger
#  koyar ve "kaynak" alanina "tahmin" yazar ki UI bunu acikca belirtsin.

# BELLEK/HIZ (tur 41): build_data() 0.25 s suruyor. Her mac icin yeniden
# cagirilinca 40 mac = 10 s kayip oluyordu (Render'da /api/canli 172 s).
# Ayni veri tum maclar icin gecerli -> tek seferlik onbellek.
_VERI_CACHE = {"t": 0.0, "obj": None}
_VERI_TTL = 120.0          # 2 dakika


def _veri(engine_mod):
    now = time.time()
    if _VERI_CACHE["obj"] is not None and (now - _VERI_CACHE["t"]) < _VERI_TTL:
        return _VERI_CACHE["obj"]
    obj = engine_mod.build_data()
    _VERI_CACHE["obj"] = obj
    _VERI_CACHE["t"] = now
    return obj


def _guc(engine_mod, div, home, away):
    """Takim gucu: gecmis mactan hucum/savunma orani. Yoksa (1.0, 1.0)."""
    try:
        data = _veri(engine_mod)
        lg, base = engine_mod._havuz_sec(div, data)
        if not lg or not base or len(lg) < 20:
            return 1.0, 1.0
        hs = engine_mod.team_stats(lg, home)
        as_ = engine_mod.team_stats(lg, away)
        nh = hs["n"]["home"]
        na = as_["n"]["away"]
        if nh + na < 4:
            return 1.0, 1.0
        per = engine_mod.per
        shrink = engine_mod.shrink
        h_gf = shrink(per(hs, "home", "gf"), base["hg"], nh)
        a_ga = shrink(per(as_, "away", "ga"), base["hg"], na)
        a_gf = shrink(per(as_, "away", "gf"), base["ag"], na)
        h_ga = shrink(per(hs, "home", "ga"), base["ag"], nh)
        gh = (h_gf / base["hg"]) * (a_ga / base["hg"])
        ga = (a_gf / base["ag"]) * (h_ga / base["ag"])
        return max(0.45, min(2.2, gh)), max(0.45, min(2.2, ga))
    except Exception:
        return 1.0, 1.0


def tahmin_hesapla(mac, engine_mod=None):
    """Istatistik OLMADAN canli tahmin.

    Girdi : mac sozlugu (skor, dakika, div, home, away)
    Cikti : tempo_hesapla() ile ayni sekilde bir sozluk, ama
            kaynak="tahmin" ve tempo_grup=None (tempo iddiasi yok).

    Neden boyle: tempo olcmek icin sut/korner sart. Olcum yoksa tempo
    UYDURULMAZ; bunun yerine gol beklentisi skor + dakika + takim gucuyle
    hesaplanir ve "tahmin" olarak isaretlenir.
    """
    dk = dakika_oku(mac)
    if dk is None:
        return None
    # 90' tamamlanmis ama state hala "in" -> uzatma payi (tur 42)
    _bitis = 120 if dk >= 90 else 90
    kalan = max(0, _bitis - dk)
    if kalan <= 0:
        return None

    hs = _f(mac.get("home_score"))
    as_ = _f(mac.get("away_score"))
    g_top = hs + as_

    # takim gucu (varsa) — yoksa 1.0 = lig ortalamasi
    gh_ = ga_ = 1.0
    if engine_mod is not None:
        try:
            gh_, ga_ = _guc(engine_mod, mac.get("div") or "", mac.get("home") or "",
                            mac.get("away") or "")
        except Exception:
            gh_ = ga_ = 1.0

    # gol beklentisi: taban hiz × iki takimin birlesik gucu
    lam = lam_kalan_hesapla(dk, 1.0, hs, as_, 0)
    guc_top = (gh_ + ga_) / 2.0
    lam = max(0.05, min(4.5, lam * max(0.55, min(1.8, guc_top))))

    p_gol = 1.0 - math.exp(-lam)

    # kalan golleri takimlara paylastir (guc oranina gore)
    pay_h = gh_ / (gh_ + ga_) if (gh_ + ga_) > 0 else 0.5
    pay_h = max(0.20, min(0.80, pay_h))
    lam_h = lam * pay_h
    lam_a = lam * (1.0 - pay_h)

    # skor durumu: onde olan takim daha az risk alir (ampirik)
    fark = abs(int(hs) - int(as_))
    if fark >= 2:
        lam_h *= 0.90
        lam_a *= 0.90

    # --- mac sonucu olasiligi (Poisson, kalan goller eklenerek)
    def pois(k, l):
        try:
            return math.exp(-l) * (l ** k) / math.factorial(k)
        except Exception:
            return 0.0

    p_ev = p_dep = p_ber = 0.0
    for i in range(6):
        for j in range(6):
            o = pois(i, lam_h) * pois(j, lam_a)
            fe, fa = int(hs) + i, int(as_) + j
            if fe > fa:
                p_ev += o
            elif fe == fa:
                p_ber += o
            else:
                p_dep += o
    tot = p_ev + p_ber + p_dep
    if tot > 0:
        p_ev, p_ber, p_dep = p_ev / tot * 100, p_ber / tot * 100, p_dep / tot * 100
    else:
        p_ev = p_ber = p_dep = 33.3
    # KURAL: asla %100 veya %0 denmez. 4-0 onde olan takim icin "kazanir"
    # demek yanlis olur — mac bitmedi. Ust sinir %97, alt sinir %1.
    p_ev, p_ber, p_dep = _sinirla3(p_ev, p_ber, p_dep)

    # --- ONUMUZDEKI 15 DAKIKADA GOL
    #  "Macin kalaninda gol" 1. dakikada zaten %93 cikar — dogru ama ise
    #  yaramaz. Bahis/karar icin anlamli olan YAKIN vadeli olasiliktir.
    lam_15 = lam_kalan_hesapla(min(_bitis - 1, dk + 15), 1.0, hs, as_, 0)
    lam_15 = max(0.0, lam_15 - lam) if lam_15 > lam else lam * (15.0 / max(1, kalan))
    lam_15 = max(0.02, min(lam, lam_15))
    p_15 = (1.0 - math.exp(-lam_15)) * 100.0

    # --- sinyal: YAKIN VADE (15 dk) uzerinden
    pg = p_gol * 100.0
    if kalan <= 8:
        sinyal, seviye, renk = "MAÇ BİTİYOR", "normal", "dim"
        yorum = "Kalan dakika yok denecek kadar az."
    elif dk < 10:
        sinyal, seviye, renk = "MAÇ YENİ BAŞLADI", "normal", "dim"
        yorum = "Henüz erken; 10. dakikadan sonra sinyal verilir."
    elif p_15 >= 55:
        sinyal, seviye, renk = "GOL YAKIN", "yuksek", "acc"
        yorum = (f"Önümüzdeki 15 dakikada gol olasılığı %{p_15:.0f}. "
                 f"Maçın kalanında {lam:.2f} gol bekleniyor.")
    elif p_15 >= 42:
        sinyal, seviye, renk = "GOL OLABİLİR", "orta", "warn"
        yorum = f"Önümüzdeki 15 dakikada gol olasılığı %{p_15:.0f}."
    elif p_15 >= 28:
        sinyal, seviye, renk = "NORMAL", "normal", "dim"
        yorum = "Gol beklentisi olağan seviyede."
    else:
        sinyal, seviye, renk = "GOL ZOR", "dusuk", "bad"
        yorum = "Yakın vadede gol beklentisi düşük."

    return dict(
        dakika=dk, kalan=kalan,
        tempo=None,                      # OLCULMEDI - uydurmuyoruz
        tempo_grup=None,
        bilesen=None,
        skor_carpan=1.0,
        skor_not="Skor + dakika + takım gücüne dayalı tahmin (maç içi istatistik yok)",
        gol=dict(ev=int(hs), dep=int(as_), toplam=int(g_top)),
        sut=None, isabetli=None, korner=None, kirmizi=0,
        hakimiyet=dict(ev=round(pay_h * 100, 1), dep=round((1 - pay_h) * 100, 1)),
        lam_kalan=round(lam, 2),
        tahmini_final=round(g_top + lam, 1),
        p_gol=round(p_gol * 100, 1),
        p_baz=round((1.0 - math.exp(-lam_kalan_hesapla(dk, 1.0, hs, as_, 0))) * 100, 1),
        gol_hiz=round(gol_hizi(dk) * 90.0, 2),
        yari=("1. yarı" if dk <= 45 else ("uzatma" if dk > 90 else "2. yarı")),
        p_fark=0.0,
        sinyal=sinyal, seviye=seviye, renk=renk, yorum=yorum,
        # --- YENI: kim kazanir
        p_ev=round(p_ev, 1),
        p_ber=round(p_ber, 1),
        p_dep=round(p_dep, 1),
        lam_ev=round(lam_h, 2),
        lam_dep=round(lam_a, 2),
        guc_ev=round(gh_, 2),
        guc_dep=round(ga_, 2),
        ev_pay=round(pay_h * 100, 1),
        dep_pay=round((1 - pay_h) * 100, 1),
        kaynak="tahmin",
        p_15=round(p_15, 1),
        lam_15=round(lam_15, 2),
        # guc verisi gercek mi? 1.00 = ligde gecmis veri YOK, ortalama kullanildi
        guc_gercek=(abs(gh_ - 1.0) > 0.02 or abs(ga_ - 1.0) > 0.02),
    )


def karma_hesapla(mac, engine_mod=None):
    """Once olcum (tempo), olmazsa tahmin. Tek giris noktasi.

    Donen sozlukte 'kaynak' alani:
      "olcum"   -> mac ici istatistik var, tempo gercekten olculdu
      "tahmin"  -> istatistik yok, skor+dakika+takim gucu ile tahmin
    """
    t = tempo_hesapla(mac)
    if t:
        # DIKKAT (tur 44): tempo_hesapla istatistik olmadan da sonuc
        # dondurebiliyor (BAZ oranlariyla). O durumda "olcum" demek
        # YANLIS — tahmini olcum gibi etiketlemek olur.
        # Gercek olcum yalnizca mac ici istatistik VARSA.
        sut = mac.get("sut") or {}
        try:
            _s = float((sut.get("ev") or 0)) + float((sut.get("dep") or 0))
        except (TypeError, ValueError):
            _s = 0.0
        gercek_olcum = _s > 0
        t["kaynak"] = "olcum" if gercek_olcum else "tahmin"
        if gercek_olcum:
            # olcumde de mac sonucu olasiligi hesapla (kim kazanir)
            try:
                ek = _sonuc_olasiligi(mac, t, engine_mod)
                t.update(ek)
            except Exception:
                pass
        else:
            # istatistiksiz: olasilik motoru tahmin_hesapla'da
            try:
                tah = tahmin_hesapla(mac, engine_mod)
                if tah:
                    for _k in ("p_ev", "p_ber", "p_dep", "p_15", "p_gol"):
                        if tah.get(_k) is not None:
                            t[_k] = tah[_k]
                    t["kaynak"] = "tahmin"
            except Exception:
                pass
        return t
    return tahmin_hesapla(mac, engine_mod)


def _sonuc_olasiligi(mac, t, engine_mod=None):
    """Olculmus tempo ile mac sonucu dagilimi."""
    dk = t["dakika"]
    kalan = t["kalan"]
    hs = int(_f(mac.get("home_score")))
    as_ = int(_f(mac.get("away_score")))
    lam = t["lam_kalan"]
    # kalan golleri sut payina gore bol
    ev_pay = (t.get("hakimiyet") or {}).get("ev") or 50.0
    pay_h = max(0.20, min(0.80, ev_pay / 100.0))
    lam_h, lam_a = lam * pay_h, lam * (1 - pay_h)
    # onde olan takim hafif geri cekilir
    fark = hs - as_
    if fark >= 2:
        lam_h *= 0.92
        lam_a *= 0.92
    elif fark <= -2:
        lam_h *= 0.92
        lam_a *= 0.92

    def pois(k, l):
        return math.exp(-l) * (l ** k) / math.factorial(k)

    p_ev = p_dep = p_ber = 0.0
    for i in range(6):
        for j in range(6):
            o = pois(i, lam_h) * pois(j, lam_a)
            fe, fa = hs + i, as_ + j
            if fe > fa:
                p_ev += o
            elif fe == fa:
                p_ber += o
            else:
                p_dep += o
    tot = p_ev + p_ber + p_dep
    if tot > 0:
        p_ev, p_ber, p_dep = p_ev / tot * 100, p_ber / tot * 100, p_dep / tot * 100
    p_ev, p_ber, p_dep = _sinirla3(p_ev, p_ber, p_dep)
    return dict(
        p_ev=round(p_ev, 1), p_ber=round(p_ber, 1), p_dep=round(p_dep, 1),
        lam_ev=round(lam_h, 2), lam_dep=round(lam_a, 2),
    )
