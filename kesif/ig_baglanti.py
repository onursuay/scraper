#!/usr/bin/env python3
"""Instagram DM sekmesi: izlenen bağlantı + sekme okuma ortak yardımcıları (16.12.2026).

Owner 16.12.2026: "Instagram linkine tıkladığım zaman o firmaya mesaj gönderildi anlamına gelecek...
mükerrer olarak manuel Instagram DM'den mesaj gönderemeyeceğim."

Google Tablolar bağlantı tıklamasını algılayamaz. Bu yüzden "Instagram" hücresi görünüşte
https://www.instagram.com/<hesap> metnini taşır, ama hedefi imzalı izleme adresidir
(render.dijimagic.com/ig/<hesap>.<imza>). İzleme hizmeti (ig_tiklama.py) tıklamayı kaydeder,
"DM Gönderildi" kutusunu işaretler, sonra Instagram'ı açar. İşaretli satırda Instagram açılmaz, uyarı verir.

Sheets çağrıları execute(num_retries=5) ile: aynı hizmet hesabı dakikada 60 okuma sınırını başka
otomasyonlarla paylaşıyor, 429 gelince üstel bekleyip yeniden dener (16.12.2026'da ölçüldü).
İmza anahtarı koda yazılmaz (depo herkese açık): IG_TIKLAMA_FILE (varsayılan ~/.claude/secrets/ig_tiklama.json).
"""
import hashlib, hmac, json, os, re

IZLEME_KOK = "https://render.dijimagic.com/ig/"
ANAHTAR_DOSYA = os.environ.get("IG_TIKLAMA_FILE", os.path.expanduser("~/.claude/secrets/ig_tiklama.json"))
SID = "11vSrTS4d7Z4x_6z-v5WOFahlkklqPKBvYlB40oeANgM"
SEKME = "Instagram DM"
# Sütunlar: A Eklenme · B Firma · C Sektör · D İlçe · E Şehir · F Instagram · G Telefon · H Web Sitesi ·
#           I E-posta · J DM Gönderildi · K Not · L DM Tarihi
BASLIK = ["Eklenme", "Firma", "Sektör", "İlçe", "Şehir", "Instagram", "Telefon", "Web Sitesi",
          "E-posta", "DM Gönderildi", "Not", "DM Tarihi"]
GENISLIK = [90, 280, 150, 110, 100, 320, 120, 260, 130, 110, 260, 140]
HESAP = re.compile(r"[a-z0-9._]{2,30}")
YASAK = re.compile(r"hastane|medipol|acibadem|medicana|memorial|macfit|medicalpark|doktorsitesi|"
                   r"doktortakvimi|kolayrandevu|clinicspots|gov\.tr|edu\.tr|bel\.tr")
HESAP_DEGIL = {"", "p", "reel", "reels", "explore", "stories", "accounts", "tv", "share", "sharer", "direct",
               "about", "developer", "invites", "instagram", "wix", "wordpress"}


def kullanici(url):
    """Instagram bağlantısından (ya da @hesap / çıplak hesap adından) hesap adı; geçersizse boş."""
    s = (url or "").strip()
    m = re.search(r"instagram\.com/(?:_u/)?@?([^/?#\s\"']+)", s, re.I)
    if m:
        ad = m.group(1)
    elif re.fullmatch(r"@?[A-Za-z0-9._]{2,30}", s):
        ad = s.lstrip("@")
    else:
        ad = ""
    ad = ad.lower().rstrip(".")
    if ad in HESAP_DEGIL or not HESAP.fullmatch(ad) or YASAK.search(ad):
        return ""
    return ad


def ig_url(ad):
    return "https://www.instagram.com/" + ad + "/"


def _anahtar():
    return json.load(open(ANAHTAR_DOSYA))["anahtar"].encode()


def imza(ad):
    return hmac.new(_anahtar(), ad.encode(), hashlib.sha256).hexdigest()[:20]


def imza_dogru(ad, verilen):
    return bool(HESAP.fullmatch(ad or "")) and hmac.compare_digest(imza(ad), verilen or "")


def izleme_url(ad):
    return IZLEME_KOK + ad + "." + imza(ad)


def formul(ad):
    """Hücrede görünen: Instagram bağlantısı. Tıklanan: izleme adresi.
    Ayraç ";": tablo Türkçe yerel ayarda, "," formülü bozar (16.12.2026'da #ERROR! ile ölçüldü)."""
    return f'=HYPERLINK("{izleme_url(ad)}";"https://www.instagram.com/{ad}")'


def izleniyor_mu(formul_metni, ad):
    return izleme_url(ad) in (formul_metni or "")


def gonderildi_mi(deger):
    return deger is True or str(deger).strip().upper() in ("TRUE", "DOĞRU", "DOGRU")


def sekme_oku(api):
    """{hesap: {"satir": n, "gonderildi": bool, "tarih": str, "firma": str, "formul": str}}"""
    deger = api.values().get(spreadsheetId=SID, range=f"'{SEKME}'!A2:L",
                             valueRenderOption="UNFORMATTED_VALUE").execute(num_retries=5).get("values", [])
    form = api.values().get(spreadsheetId=SID, range=f"'{SEKME}'!F2:F",
                            valueRenderOption="FORMULA").execute(num_retries=5).get("values", [])
    sonuc = {}
    for i, r in enumerate(deger):
        r = r + [""] * (12 - len(r))
        ad = kullanici(str(r[5]))
        if not ad or ad in sonuc:
            continue
        sonuc[ad] = {"satir": i + 2, "gonderildi": gonderildi_mi(r[9]), "tarih": str(r[11] or ""),
                     "firma": str(r[1] or ""), "formul": (form[i][0] if i < len(form) and form[i] else "")}
    return sonuc


def baglantilari_izle(api, sekme=None):
    """İzleme bağlantısı olmayan Instagram hücrelerini izlenen bağlantıya çevirir; geri okur.
    Dönüş: (çevrilen, izlenmeyen kalan)."""
    sekme = sekme or sekme_oku(api)
    veri = [{"range": f"'{SEKME}'!F{s['satir']}", "values": [[formul(ad)]]}
            for ad, s in sekme.items() if not izleniyor_mu(s["formul"], ad)]
    for i in range(0, len(veri), 500):
        api.values().batchUpdate(spreadsheetId=SID, body={"valueInputOption": "USER_ENTERED",
                                                          "data": veri[i:i + 500]}).execute(num_retries=5)
    geri = sekme_oku(api) if veri else sekme
    kalan = [ad for ad, s in geri.items() if not izleniyor_mu(s["formul"], ad)]
    return len(veri), kalan
