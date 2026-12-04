"""
ScoutTR — Web Push bildirimleri (PWA)

iPhone/iPad (iOS 16.4+ ve "Ana Ekrana Eklenmiş" PWA) ve Android'de çalışır.
VAPID anahtarları ilk çalıştırmada otomatik üretilir (scout/cache/vapid.json).

Kullanım:
    import push
    push.init()                       # anahtarları yükle/üret
    n = push.notify_top(threshold=78) # eşiği geçen maçları bildir

Davranış:
  - Aynı maç için 12 saat içinde ikinci bildirim gitmez (spam koruması)
  - Bildirime dokununca uygulama ilgili maçla açılır
"""
import os, json, time, base64

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "cache")
os.makedirs(CACHE, exist_ok=True)
VAPID_FILE = os.path.join(CACHE, "vapid.json")
VAPID_PEM = os.path.join(CACHE, "vapid_private.pem")   # pywebpush dosya yolu bekler
SUBS_FILE = os.path.join(CACHE, "push_subs.json")
SENT_FILE = os.path.join(CACHE, "push_sent.json")
RESEND_HOURS = 12

_state = {"vapid": None, "ok": False}


def _write_pem(pem):
    """pywebpush yalnızca dosya yolu kabul eder."""
    try:
        if pem and (not os.path.exists(VAPID_PEM) or open(VAPID_PEM).read().strip() != pem.strip()):
            with open(VAPID_PEM, "w") as f:
                f.write(pem)
            os.chmod(VAPID_PEM, 0o600)
    except Exception:
        pass


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def init():
    """VAPID anahtarlarını yükle veya üret."""
    if _state["vapid"]:
        return _state["vapid"]
    try:
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import serialization
    except Exception as e:
        _state["ok"] = False
        return {"error": f"cryptography yok: {e}"}

    if os.path.exists(VAPID_FILE):
        try:
            v = json.load(open(VAPID_FILE))
            _write_pem(v.get("private_pem", ""))
            _state["vapid"] = v
            _state["ok"] = True
            return v
        except Exception:
            pass

    # yeni çift üret (P-256)
    priv = ec.generate_private_key(ec.SECP256R1())
    # pywebpush PEM bekler; TraditionalOpenSSL en uyumlu biçim
    priv_pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption()).decode()
    pub = priv.public_key().public_bytes(
        encoding=serialization.Encoding.X962,
        format=serialization.PublicFormat.UncompressedPoint)
    v = {"private_pem": priv_pem, "public_b64": _b64(pub)}
    json.dump(v, open(VAPID_FILE, "w"))
    os.chmod(VAPID_FILE, 0o600)
    _write_pem(priv_pem)
    _state["vapid"] = v
    _state["ok"] = True
    return v


def public_key():
    v = init()
    return v.get("public_b64") if isinstance(v, dict) else None


# ---------------------------------------------------------------- abonelikler

def _load(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default


def _save(path, obj):
    json.dump(obj, open(path, "w"), indent=1)


def subscribe(sub):
    """Tarayıcıdan gelen PushSubscription'ı kaydet."""
    if not sub or not sub.get("endpoint"):
        return {"ok": False, "error": "geçersiz abonelik"}
    subs = _load(SUBS_FILE, [])
    subs = [s for s in subs if s.get("endpoint") != sub["endpoint"]]
    sub["added"] = int(time.time())
    subs.append(sub)
    _save(SUBS_FILE, subs)
    return {"ok": True, "count": len(subs)}


def unsubscribe(endpoint):
    subs = [s for s in _load(SUBS_FILE, []) if s.get("endpoint") != endpoint]
    _save(SUBS_FILE, subs)
    return {"ok": True, "count": len(subs)}


def subscribers():
    return _load(SUBS_FILE, [])


# ---------------------------------------------------------------- gönderim

def send_one(sub, title, body, url="/", tag=None):
    """Tek aboneye bildirim gönder."""
    v = init()
    if not v.get("private_pem"):
        return {"ok": False, "error": "VAPID yok"}
    try:
        from pywebpush import webpush, WebPushException
    except Exception as e:
        return {"ok": False, "error": f"pywebpush yok: {e}"}

    payload = json.dumps({
        "title": title, "body": body, "url": url, "tag": tag or "scouttr",
        "icon": "/static/icons/icon-192.png",
        "badge": "/static/icons/favicon-32.png",
    }, ensure_ascii=False)

    try:
        webpush(
            subscription_info=sub,
            data=payload,
            vapid_private_key=VAPID_PEM,
            vapid_claims={"sub": "mailto:scouttr@localhost"},
            timeout=15,
        )
        return {"ok": True}
    except Exception as e:
        msg = str(e)
        gone = ("410" in msg) or ("404" in msg) or ("unsubscribed" in msg.lower())
        if "p256dh" in msg.lower() or "deserialize" in msg.lower():
            msg = "Abonelik anahtarı bozuk — cihazdan bildirimi kapatıp yeniden aç."
        elif "connection" in msg.lower() or "timed out" in msg.lower():
            msg = "Push servisine ulaşılamadı (ağ)."
        return {"ok": False, "error": msg[:200], "gone": gone}


def broadcast(title, body, url="/", tag=None):
    """Tüm abonelere gönder; ölü abonelikleri temizle."""
    subs = subscribers()
    sent, dead = 0, 0
    for s in subs:
        r = send_one(s, title, body, url, tag)
        if r.get("ok"):
            sent += 1
        elif r.get("gone"):
            dead += 1
            unsubscribe(s["endpoint"])
    return {"sent": sent, "dead": dead, "total": len(subs)}


def notify_top(threshold=78, date_dmY=None, top=5):
    """Eşiği geçen maçlar için bildirim gönder (spam korumalı)."""
    import engine
    if not subscribers():
        return {"ok": False, "error": "abone yok"}

    items, _ = engine.scan(date_dmY, top=top)
    sent_log = _load(SENT_FILE, {})
    now = time.time()
    fired = []

    for a in items:
        if a["score"] < threshold:
            continue
        key = f"{a['home']}|{a['away']}|{a.get('date')}"
        last = sent_log.get(key, 0)
        if now - last < RESEND_HOURS * 3600:
            continue
        bm = a.get("best_model_pick") or {}
        title = f"⚡ {a['home']}–{a['away']}"
        body = (f"{bm.get('label','')} %{bm.get('model','')} · "
                f"skor {a['score']}/100 · {a['league']}")
        r = broadcast(title, body, url="/?match=" + str(len(fired)),
                      tag=f"m{int(now)}")
        sent_log[key] = now
        fired.append({"match": f"{a['home']} - {a['away']}", **r})

    _save(SENT_FILE, sent_log)
    return {"ok": True, "fired": fired, "count": len(fired)}


if __name__ == "__main__":
    v = init()
    print("VAPID public key:", (v.get("public_b64") or "")[:32], "…")
    print("abone sayısı:", len(subscribers()))
    print(json.dumps(notify_top(78), ensure_ascii=False, indent=1))
