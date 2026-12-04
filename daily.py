"""
ScoutTR — Günlük otomatik görevler

Her sabah (varsayılan 09:00) ve her akşam (18:00):
  • Günün fikstürünü tarar
  • Eşiği (varsayılan 78) geçen maçlar için Web Push bildirimi gönderir
  • Telegram bağlıysa özet raporu yollar

Sabah tüm günün maçları, akşam sadece "henüz başlamamış + skoru yüksek" olanlar.

Kullanım:
    python3 daily.py              # zamanlanmış döngü
    python3 daily.py --once       # tek seferlik çalıştır (test)
    python3 daily.py --once --slot=morning
"""
import os, sys, json, time, datetime

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import engine

try:
    import push
except Exception:
    push = None
try:
    import telegram_bot
except Exception:
    telegram_bot = None

STATE = os.path.join(BASE, "cache", "daily_state.json")
SLOTS = [7, 9, 13, 18, 21]          # bu saatlerde kontrol et (sadece ilgili slotta 1 kez)
THRESHOLD = int(os.environ.get("DAILY_THRESHOLD", "78"))
TOP = int(os.environ.get("DAILY_TOP", "5"))


def _load():
    try:
        return json.load(open(STATE))
    except Exception:
        return {}


def _save(d):
    json.dump(d, open(STATE, "w"), indent=1)


def already_done(key):
    st = _load()
    return st.get(key) is True


def mark_done(key):
    st = _load()
    st[key] = True
    # 7 günden eski kayıtları temizle
    cut = (datetime.date.today() - datetime.timedelta(days=7)).strftime("%Y-%m-%d")
    for k in list(st):
        if k[:10] < cut:
            del st[k]
    _save(st)


def run_slot(slot_name, date_dmY=None):
    """Bir slotu çalıştır: tara → push → telegram."""
    log = {"slot": slot_name, "date": date_dmY, "push": None, "telegram": None}
    try:
        items, total = engine.scan(date_dmY, top=TOP)
    except Exception as e:
        log["error"] = f"scan: {e}"
        return log
    log["scanned"] = total
    log["candidates"] = len(items)
    if not items:
        return log

    strong = [a for a in items if a["score"] >= THRESHOLD]
    log["strong"] = len(strong)

    # --- Web Push
    if push is not None and strong:
        try:
            log["push"] = push.notify_top(threshold=THRESHOLD, date_dmY=date_dmY, top=TOP)
        except Exception as e:
            log["push"] = {"error": str(e)}

    # --- Telegram
    if telegram_bot is not None and telegram_bot.enabled():
        try:
            txt = telegram_bot.build_report(date_dmY, top=TOP)
            r = telegram_bot.send(txt)
            log["telegram"] = {"ok": bool(r.get("ok")), "error": r.get("error")}
        except Exception as e:
            log["telegram"] = {"error": str(e)}
    return log


def today_dmY():
    return datetime.date.today().strftime("%d/%m/%Y")


def run_forever():
    print(f"Günlük görevler aktif · slotlar: {SLOTS} · eşik: {THRESHOLD}")
    if push is None or not push.public_key():
        print("  ⚠️ Web Push kapalı (VAPID yok)")
    if telegram_bot is None or not telegram_bot.enabled():
        print("  ⚠️ Telegram kapalı (TELEGRAM_TOKEN yok)")
    while True:
        now = datetime.datetime.now()
        today = now.strftime("%Y-%m-%d")
        for h in SLOTS:
            key = f"{today}_{h:02d}"
            if now.hour == h and not already_done(key):
                slot = "morning" if h < 12 else ("midday" if h < 17 else "evening")
                print(f"[{now:%H:%M}] slot {h:02d} çalışıyor…")
                r = run_slot(slot, today_dmY())
                print("   ", json.dumps(r, ensure_ascii=False))
                mark_done(key)
        time.sleep(45)


if __name__ == "__main__":
    if "--once" in sys.argv:
        slot = "manual"
        for a in sys.argv:
            if a.startswith("--slot="):
                slot = a.split("=", 1)[1]
        print(json.dumps(run_slot(slot, today_dmY()), ensure_ascii=False, indent=1))
    else:
        run_forever()
