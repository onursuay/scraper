#!/usr/bin/env python3
"""Instagram DM izleme hizmeti (16.12.2026). Sunucuda systemd ile çalışır: 127.0.0.1:5061,
Caddy render.dijimagic.com/ig/* yolunu buraya yönlendirir (scanner.onursuay.com bu sunucuya çözülmüyor, 16.12).

Akış (Owner 16.12.2026: "Instagram linkine tıkladığım zaman o firmaya mesaj gönderildi anlamına gelecek"):
  GET  /ig/<hesap>.<imza>    imza doğrulanır, sekmedeki satır okunur.
       - "DM Gönderildi" işaretliyse Instagram AÇILMAZ, "daha önce gönderildi (tarih)" uyarısı gösterilir.
       - İşaretli değilse sayfa kaydı ister (POST), kayıt geri okununca Instagram'a yönlenir.
  POST /ig/<hesap>.<imza>/k  satırda J (DM Gönderildi) = TRUE, L (DM Tarihi) = şimdi; ikisi geri okunur.
Kayıt yalnız sayfadaki betikten gelen POST ile düşer: bağlantı önizlemesi yapan botlar (GET) kayıt düşürmez.
Kayıt yapılamazsa Instagram açılmaz (kayıtsız gönderim = ileride mükerrer DM riski).
Owner kutuyu elle kaldırırsa bağlantı yeniden açılır: tek doğru kaynak tablodur.
Her tıklama /opt/firma-kesif/ig_tiklama.jsonl dosyasına da yazılır.
"""
import datetime as dt, html, json, os, re, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from google.oauth2 import service_account
from googleapiclient.discovery import build
import ig_baglanti as ib

PORT = int(os.environ.get("IG_TIKLAMA_PORT", "5061"))
KAYIT = os.environ.get("IG_TIKLAMA_KAYIT", "/opt/firma-kesif/ig_tiklama.jsonl")
SA = os.environ.get("SHEETS_SA_FILE", os.path.expanduser("~/.claude/secrets/lead-crm-bot-key.json"))
TR = dt.timezone(dt.timedelta(hours=3))
YOL = re.compile(r"^/ig/([a-z0-9._]{2,30})\.([0-9a-f]{20})(/k)?/?$")
KILIT = threading.Lock()
_api = None


def api():
    global _api
    if _api is None:
        c = service_account.Credentials.from_service_account_file(SA, scopes=["https://www.googleapis.com/auth/spreadsheets"])
        _api = build("sheets", "v4", credentials=c, cache_discovery=False).spreadsheets()
    return _api


def satir_bul(ad):
    return ib.sekme_oku(api()).get(ad)


def kaydet(ad, ua):
    """Dönüş: ("kaydedildi"|"zaten"|"yok", tarih, firma)."""
    with KILIT:
        s = satir_bul(ad)
        if not s:
            sonuc = ("yok", "", "")
        elif s["gonderildi"]:
            sonuc = ("zaten", s["tarih"], s["firma"])
        else:
            simdi = dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M")
            api().values().batchUpdate(spreadsheetId=ib.SID, body={"valueInputOption": "RAW", "data": [
                {"range": f"'{ib.SEKME}'!J{s['satir']}", "values": [[True]]},
                {"range": f"'{ib.SEKME}'!L{s['satir']}", "values": [[simdi]]}]}).execute(num_retries=5)
            geri = satir_bul(ad)
            if not geri or not geri["gonderildi"] or geri["tarih"] != simdi:
                raise RuntimeError("tabloya yazılan kayıt geri okunamadı")
            sonuc = ("kaydedildi", simdi, s["firma"])
        with open(KAYIT, "a", encoding="utf-8") as f:
            f.write(json.dumps({"zaman": dt.datetime.now(TR).isoformat(timespec="seconds"), "hesap": ad,
                                "sonuc": sonuc[0], "ua": (ua or "")[:120]}, ensure_ascii=False) + "\n")
        return sonuc


STIL = """<style>body{font:16px/1.6 -apple-system,Segoe UI,Roboto,sans-serif;background:#f4f5f8;color:#1d2433;margin:0;
display:flex;min-height:100vh;align-items:center;justify-content:center}main{background:#fff;max-width:460px;margin:24px;
padding:28px 30px;border-radius:14px;box-shadow:0 6px 24px rgba(29,36,51,.08)}h1{font-size:20px;margin:0 0 10px}
.uyari h1{color:#b3261e}p{margin:8px 0}small{color:#5b6475}</style>"""


def sayfa(baslik, govde, sinif="", betik=""):
    return (f"<!doctype html><html lang=tr><head><meta charset=utf-8><meta name=viewport content='width=device-width,"
            f"initial-scale=1'><meta name=robots content=noindex><title>{html.escape(baslik)}</title>{STIL}</head>"
            f"<body><main class='{sinif}'><h1>{html.escape(baslik)}</h1>{govde}</main>{betik}</body></html>")


def uyari_sayfasi(ad, tarih, firma):
    return sayfa("Bu firmaya daha önce DM gönderildi",
                 f"<p><b>{html.escape(firma or '@' + ad)}</b> (@{html.escape(ad)})</p>"
                 f"<p>Gönderim kaydı: <b>{html.escape(tarih or 'tarih yok')}</b></p>"
                 "<p>Mükerrer mesaj gönderilmemesi için Instagram açılmadı.</p>"
                 "<p><small>Yeniden göndermeniz gerekiyorsa tablodaki “DM Gönderildi” kutusunu kaldırıp "
                 "bağlantıya yeniden tıklayın.</small></p>", "uyari")


def yonlendirme_sayfasi(ad, yol):
    hedef = json.dumps(ib.ig_url(ad))
    betik = f"""<script>
fetch({json.dumps(yol + '/k')},{{method:'POST',headers:{{'X-Ig':'1'}}}}).then(r=>r.json()).then(j=>{{
 if(j.durum==='kaydedildi'){{location.replace({hedef});return}}
 document.querySelector('main').className='uyari';
 document.querySelector('main').innerHTML=j.sayfa||'<h1>Kayıt yapılamadı</h1><p>Instagram açılmadı. Birkaç saniye sonra yeniden deneyin.</p>';
}}).catch(()=>{{document.querySelector('main').className='uyari';document.querySelector('main').innerHTML='<h1>Kayıt yapılamadı</h1><p>Instagram açılmadı. Birkaç saniye sonra yeniden deneyin.</p>'}});
</script>"""
    return sayfa("Instagram açılıyor…", f"<p>@{html.escape(ad)} için gönderim kaydı düşülüyor.</p>"
                 "<noscript><p>Kayıt için tarayıcıda JavaScript açık olmalı.</p></noscript>", "", betik)


def govde_cikar(s):
    m = re.search(r"<main[^>]*>(.*)</main>", s, re.S)
    return m.group(1) if m else ""


class Isleyici(BaseHTTPRequestHandler):
    server_version = "ig"
    sys_version = ""

    def log_message(self, *a):
        pass

    def gonder(self, kod, icerik, tur="text/html; charset=utf-8"):
        b = icerik.encode()
        self.send_response(kod)
        for k, v in (("Content-Type", tur), ("Content-Length", str(len(b))), ("Cache-Control", "no-store"),
                     ("X-Robots-Tag", "noindex, nofollow"), ("Referrer-Policy", "no-referrer"),
                     ("X-Content-Type-Options", "nosniff")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def eslestir(self):
        m = YOL.match(self.path.split("?")[0])
        if not m or not ib.imza_dogru(m.group(1), m.group(2)):
            return None, None
        return m.group(1), m.group(3)

    def do_GET(self):
        ad, k = self.eslestir()
        if not ad or k:
            return self.gonder(404, sayfa("Bağlantı geçersiz", "<p>Bu bağlantı tanınmadı.</p>", "uyari"))
        try:
            s = satir_bul(ad)
        except Exception:
            return self.gonder(503, sayfa("Tablo okunamadı", "<p>Instagram açılmadı. Birkaç saniye sonra yeniden deneyin.</p>", "uyari"))
        if not s:
            return self.gonder(404, sayfa("Hesap listede yok", f"<p>@{html.escape(ad)} Instagram DM sekmesinde bulunamadı.</p>", "uyari"))
        if s["gonderildi"]:
            return self.gonder(200, uyari_sayfasi(ad, s["tarih"], s["firma"]))
        self.gonder(200, yonlendirme_sayfasi(ad, self.path.split("?")[0].rstrip("/")))

    def do_POST(self):
        ad, k = self.eslestir()
        if not ad or not k or self.headers.get("X-Ig") != "1":
            return self.gonder(404, json.dumps({"durum": "gecersiz"}), "application/json")
        try:
            durum, tarih, firma = kaydet(ad, self.headers.get("User-Agent"))
        except Exception:
            return self.gonder(503, json.dumps({"durum": "hata"}), "application/json")
        yanit = {"durum": durum}
        if durum == "zaten":
            yanit["sayfa"] = govde_cikar(uyari_sayfasi(ad, tarih, firma))
        elif durum == "yok":
            yanit["sayfa"] = f"<h1>Hesap listede yok</h1><p>@{html.escape(ad)} Instagram DM sekmesinde bulunamadı.</p>"
        self.gonder(200, json.dumps(yanit, ensure_ascii=False), "application/json")


if __name__ == "__main__":
    ib.imza("deneme")  # anahtar dosyası okunamıyorsa başlarken dursun
    ThreadingHTTPServer(("127.0.0.1", PORT), Isleyici).serve_forever()
