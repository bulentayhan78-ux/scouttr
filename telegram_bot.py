"""
ScoutTR — Telegram botu

İki mod:
  1) Zamanlanmış rapor : her sabah belirlenen saatte "günün en verimli maçları" gönderir
  2) Komut modu        : /bugun /tara /mac /yardim komutlarını yanıtlar

Kurulum (2 dakika):
  1. Telegram'da @BotFather → /newbot → token al
  2. Mesaj at: telegram_bot.py çalışırken kendi botuna "/id" yaz → chat_id öğren
  3. Ortam değişkenleri:
       export TELEGRAM_TOKEN="123456:ABC..."
       export TELEGRAM_CHAT="123456789"
  4. python3 telegram_bot.py            → zamanlanmış mod
     python3 telegram_bot.py --poll     → komut modu (sürekli dinler)
"""
import os, sys, time, json, datetime, urllib.request, urllib.parse

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import engine

TOKEN = (os.environ.get("TELEGRAM_TOKEN") or "").strip()
CHAT = (os.environ.get("TELEGRAM_CHAT") or "").strip()
SEND_HOUR = int(os.environ.get("TELEGRAM_HOUR", "9"))     # sabah 09:00
TOP_N = int(os.environ.get("TELEGRAM_TOP", "5"))
STATE = os.path.join(BASE, "cache", "tg_state.json")


def enabled():
    return bool(TOKEN)


# ---------------------------------------------------------------- gönderim

def send(text, chat=None, markdown=True):
    if not TOKEN:
        return {"ok": False, "error": "TELEGRAM_TOKEN yok"}
    chat = chat or CHAT
    if not chat:
        return {"ok": False, "error": "TELEGRAM_CHAT yok"}
    payload = {"chat_id": chat, "text": text,
               "disable_web_page_preview": "true"}
    if markdown:
        payload["parse_mode"] = "Markdown"
    data = urllib.parse.urlencode(payload).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read())
    except Exception as e:
        # Markdown hatasında düz metin olarak tekrar dene
        if markdown:
            return send(text, chat, markdown=False)
        return {"ok": False, "error": str(e)}


# ---------------------------------------------------------------- rapor

def build_report(date_dmY=None, top=TOP_N):
    """Markdown raporu üret. Yalnızca henüz başlamamış maçlar (TSİ)."""
    # baslamis/bitmis maclari ele, saatleri TSİ'ye cevir
    fx = engine.fixtures_for(date_dmY)
    if date_dmY:
        fx = [f for f in fx if f["date"] == date_dmY]
    fx = engine.sadece_baslamamis(fx)
    data = engine.build_data()
    top_items = []
    for f in fx:
        a = engine.analyze_fixture(f, data)
        if a:
            top_items.append(a)
    top_items.sort(key=lambda a: -a["score"])
    top_items = top_items[:top]
    total = len(fx)
    if not top_items:
        return ("📭 Bugün oynanacak (henüz başlamamış) maç bulunamadı.\n"
                "TSİ: " + engine.tr_simdi() + "\nTarih: " + (date_dmY or "geniş"))

    L = []
    L.append(f"⚽ *ScoutTR — Günün En Verimli Maçları*")
    L.append(f"📅 `{date_dmY or 'geniş tarama'}` · {total} maç (hepsi henüz başlamadı)")
    L.append(f"🕐 Tüm saatler Türkiye Saati (UTC+3) · şu an {engine.tr_simdi()}")
    L.append("─" * 26)

    for i, a in enumerate(top_items, 1):
        bm = a.get("best_model_pick") or {}
        bv = a.get("best_value")
        P = a["probs"]; C = a["corners"]; K = a["cards"]; F = a["first_half"]
        L.append("")
        L.append(f"*{i}. {a['home']} — {a['away']}*")
        L.append(f"🏆 {a['league']} · ⏰ {a['time'] or '—'} TSİ")

        # öne çıkan seçim
        if bm:
            L.append(f"🎯 *{bm['label']}* → %{bm['model']}")
        if bv and bv.get("edge", 0) > 0:
            L.append(f"💎 Değer: +{bv['edge']} puan (model piyasadan iyimser)")

        L.append(f"📊 1X2: %{P['p1']} / %{P['px']} / %{P['p2']}")
        L.append(f"⚽ Gol: 1.5Ü %{P['over15']} · 2.5Ü %{P['over25']} · KG %{P['btts']}")
        L.append(f"🚩 Korner: {C['expected']} (ev {C['home']} / dep {C['away']})")
        L.append(f"  9.5Ü %{C['lines'].get('9.5',{}).get('over','—')} · 10.5Ü %{C['lines'].get('10.5',{}).get('over','—')}")
        L.append(f"🟨 Kart: {K['expected']} · 4.5Ü %{K['lines'].get('4.5',{}).get('over','—')}")
        L.append(f"⏱️ İY 0.5Ü %{F['over05']} · gollerin %{F['ht_share_pct']}'i ilk yarıda")

        # sakatlık özeti
        sq = a.get("squad") or {}
        for side, team in (("home", a["home"]), ("away", a["away"])):
            s = sq.get(side)
            if s and s.get("count"):
                names = ", ".join(str(p.get("player")) for p in (s.get("players") or [])[:3])
                L.append(f"🏥 {team}: {s['count']} eksik ({names})")

        L.append(f"📈 Sıralama: {a['score']}/100 · Model güveni %{a['confidence']}")
        L.append("─" * 26)

    L.append("")
    L.append("⚠️ Olasılıklar tahminidir, kesinlik yoktur.")
    L.append("🤖 ScoutTR · xG + Poisson + piyasa kalibrasyonu")
    return "\n".join(L)


def today_dmY():
    d = datetime.date.today()
    return d.strftime("%d/%m/%Y")


# ---------------------------------------------------------------- komutlar

def handle_command(text, chat):
    t = (text or "").strip().lower()
    if t.startswith("/start") or t.startswith("/yardim") or t.startswith("/help"):
        return send(
            "⚽ *ScoutTR Bot*\n\n"
            "/bugun — bugünün en verimli maçları\n"
            "/tara `29/11/2026` — belirli tarihi tara\n"
            "/mac `Fenerbahce` `Erzurumspor` `T1` — tek maç analizi\n"
            "/sakat `Arsenal` `E0` — sakatlık listesi\n"
            "/id — chat id'ni öğren\n\n"
            "Lig kodları: T1 E0 SP1 I1 D1 F1 N1 P1 B1 G1",
            chat)
    if t.startswith("/id"):
        return send(f"Chat ID: `{chat}`", chat)
    if t.startswith("/bugun"):
        send("⏳ Analiz ediliyor…", chat)
        return send(build_report(today_dmY()), chat)
    if t.startswith("/tara"):
        parts = t.split()
        d = parts[1] if len(parts) > 1 else today_dmY()
        send(f"⏳ {d} taranıyor…", chat)
        return send(build_report(d), chat)
    if t.startswith("/mac"):
        parts = (text or "").split()
        if len(parts) < 4:
            return send("Kullanım: /mac `EvSahibi` `Deplasman` `LigKodu`\nÖrn: /mac Fenerbahce Erzurumspor T1", chat)
        home, away, div = parts[1], parts[2], parts[3].upper()
        data = engine.build_data()
        fx = dict(div=div, league=engine.DIVS.get(div, div), date="", time="",
                  home=home, away=away, ref="", oh=None, od=None, oa=None,
                  o_over=None, o_under=None)
        a = engine.analyze_fixture(fx, data)
        if not a:
            return send("❌ Bu maç için yeterli veri yok. Takım adını ASCII yaz (Fenerbahce).", chat)
        P = a["probs"]
        msg = (f"⚽ *{home} — {away}*\n"
               f"📊 1X2: %{P['p1']} / %{P['px']} / %{P['p2']}\n"
               f"⚽ 2.5Ü %{P['over25']} · KG %{P['btts']}\n"
               f"🚩 Korner {a['corners']['expected']} · 9.5Ü %{a['corners']['lines'].get('9.5',{}).get('over','—')}\n"
               f"🎯 Öne çıkan: *{a['best_model_pick']['label']}* %{a['best_model_pick']['model']}\n"
               f"📈 Skor {a['score']}/100")
        return send(msg, chat)
    if t.startswith("/sakat"):
        parts = (text or "").split()
        if len(parts) < 2:
            return send("Kullanım: /sakat `Takim` `LigKodu`", chat)
        team = parts[1]; div = parts[2].upper() if len(parts) > 2 else "E0"
        import squads
        info = squads.injuries_for(team, div)
        if not info.get("available") or not info.get("players"):
            return send(f"ℹ️ {team}: yapılandırılmış sakatlık verisi yok.\n{info.get('note','')}", chat)
        lines = [f"🏥 *{team}* — {info['count']} eksik"]
        for p in info["players"][:10]:
            lines.append(f"• {p['player']} — {p.get('reason','—')} ({p.get('status','')})")
        return send("\n".join(lines), chat)
    return send("Bilinmeyen komut. /yardim yaz.", chat)


# ---------------------------------------------------------------- döngüler

def run_scheduler():
    """Her gün SEND_HOUR'da rapor gönder (tek sefer)."""
    if not enabled():
        print("TELEGRAM_TOKEN yok — zamanlanmış mod kapalı.")
        return
    print(f"Zamanlanmış mod: her gün {SEND_HOUR:02d}:00 → {TOP_N} maç")
    while True:
        now = datetime.datetime.now()
        key = now.strftime("%Y-%m-%d")
        sent = {}
        if os.path.exists(STATE):
            try:
                sent = json.load(open(STATE))
            except Exception:
                sent = {}
        if now.hour == SEND_HOUR and sent.get("last") != key:
            print(f"[{now:%H:%M}] rapor gönderiliyor…")
            r = send(build_report(today_dmY()))
            if r.get("ok"):
                sent["last"] = key
                json.dump(sent, open(STATE, "w"))
                print("  ✅ gönderildi")
            else:
                print("  ❌", r)
        time.sleep(60)


def run_poll():
    """Komut modu — Telegram'dan gelen mesajları dinler."""
    if not enabled():
        print("TELEGRAM_TOKEN yok — komut modu kapalı.")
        return
    print("Komut modu: dinleniyor… (Ctrl+C ile çık)")
    offset = 0
    while True:
        try:
            url = f"https://api.telegram.org/bot{TOKEN}/getUpdates?timeout=30&offset={offset}"
            with urllib.request.urlopen(url, timeout=40) as r:
                d = json.loads(r.read())
            for u in d.get("result", []):
                offset = u["update_id"] + 1
                msg = u.get("message") or {}
                txt = msg.get("text") or ""
                chat = str((msg.get("chat") or {}).get("id") or "")
                if txt and chat:
                    print(f"← {chat}: {txt}")
                    handle_command(txt, chat)
        except KeyboardInterrupt:
            print("\nçıkıldı")
            return
        except Exception as e:
            print("hata:", e)
            time.sleep(5)


if __name__ == "__main__":
    if "--poll" in sys.argv:
        run_poll()
    elif "--now" in sys.argv:
        print(build_report(today_dmY()))
    else:
        run_scheduler()
