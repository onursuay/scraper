#!/usr/bin/env python3
"""Günlük otomatik firma bulma hattı (13.12.2026, sunucuda cron ile hafta içi çalışır).

Sıra: (1) Places taraması, bu koşuda en çok GUNLUK_ISTEK istek (20.12.2026'dan beri: Ankara ANKARA_PAYI,
kalanı Konya/Eskişehir/Afyonkarahisar; bir taraf bitince hak ötekine geçer) → (2) yeni adayların adresini SMTP ile doğrula → (3) yalnız "gecerli" adresleri Scanner
tablosuna ve DijiMagic Email Marketing kuyruğuna aktar (rampa + geri dönme freni aktar_dijimagic.py'de).
(4) Instagram hesabı
bulunan firmalar "Instagram DM" sekmesine yazılır (mesajı Owner elle gönderir).
Gönderimi DijiMagic'in kendi zamanlayıcısı yapar. Sonuç durum.json'a yazılır.

Uyarı (14.12.2026, Owner: "sistemde aksama istemiyorum"): bir adım hata verirse, MillionVerifier kredisi
azalırsa/biterse ya da geri dönme freni gönderimi durdurursa Owner'a e-posta gider (DijiMagic nöbetinin
kanalı; gönderen info@dijimagic.com, alıcı ayar dosyasındaki "uyari_alici"). Aynı sorun 3 günde bir yeniden bildirilir,
düzelince "düzeldi" e-postası gider. SMTP ayarı UYARI_MAIL_FILE (dijimagic_mail.json biçimi).
"""
import json, os, smtplib, ssl, subprocess, sys, datetime as dt
from email.message import EmailMessage

BURASI = os.path.dirname(os.path.abspath(__file__))
PY = sys.executable
GUNLUK_ISTEK = 60          # 20.12.2026 Owner onayı: 30 → 60. Cloud günlük SearchText kotası 70; aylık tavan 990 tara_places.py'de
ANKARA_PAYI = 30           # günlük isteğin Ankara'ya ayrılan kısmı; kalanı Konya/Eskişehir/Afyonkarahisar, biri bitince pay ötekine geçer
DURUM = os.path.join(BURASI, "durum.json")
DEFTER = os.path.join(BURASI, "_places_defter.json")
KREDI = os.path.join(BURASI, "_mv_kredi.json")
UYARI_DURUM = os.path.join(BURASI, "_uyari_durum.json")
UYARI_MAIL = os.environ.get("UYARI_MAIL_FILE", os.path.expanduser("~/.claude/secrets/dijimagic_mail.json"))
KREDI_ESIK = 100            # ~1 haftalık ihtiyaç
TEKRAR_GUN = 3


def posta_gonder(konu, govde):
    m = json.load(open(UYARI_MAIL))
    e = EmailMessage()
    e["From"], e["To"], e["Subject"] = f"DijiMagic Firma Keşif <{m['hesap']}>", m["uyari_alici"], konu
    e.set_content(govde)
    with smtplib.SMTP_SSL(m["smtp"]["sunucu"], int(m["smtp"]["port"]), context=ssl.create_default_context(), timeout=60) as s:
        s.login(m["hesap"], m["parola"])
        s.send_message(e)


def sorunlari_bul(durum):
    sorun = {}
    for a in durum["adimlar"]:
        if a["cikis"] != 0:
            sorun["adim:" + a["adim"]] = f"'{a['adim']}' adımı hata verdi: " + " / ".join(a["son_satirlar"][-3:])
        if a.get("fren"):
            sorun["fren"] = ("Geri dönme freni devrede: son gönderimlerde geri dönme %2'yi aştı, yeni firma "
                             "listeye eklenmiyor. Geri dönen adresler incelenmeli.")
    if "hata" in durum:
        sorun["genel"] = "Günlük iş beklenmedik biçimde durdu: " + durum["hata"]
    try:
        k = json.load(open(KREDI)).get("kredi")
        if k is not None and k <= 0:
            sorun["kredi"] = "MillionVerifier kredisi bitti; yeni firmalar doğrulanamıyor ve listeye girmiyor."
        elif k is not None and k < KREDI_ESIK:
            sorun["kredi"] = f"MillionVerifier kredisi azaldı: {k} kaldı (yaklaşık 1 haftalık). 10.000 kredi 39 dolar."
    except (OSError, ValueError):
        pass
    return sorun


def uyar(durum):
    try:
        onceki = json.load(open(UYARI_DURUM))
    except (OSError, ValueError):
        onceki = {}
    simdi = dt.datetime.now()
    sorun = sorunlari_bul(durum)
    gidecek = [m for a, m in sorun.items()
               if a not in onceki or simdi - dt.datetime.fromisoformat(onceki[a]) >= dt.timedelta(days=TEKRAR_GUN)]
    duzelen = [a for a in onceki if a not in sorun]
    yeni = {a: (simdi.isoformat(timespec="seconds") if sorun[a] in gidecek else onceki[a]) for a in sorun}
    try:
        if gidecek:
            posta_gonder("DijiMagic firma keşfi: dikkat gerekiyor",
                         "Günlük otomatik firma bulma işinde sorun var:\n\n- " + "\n- ".join(gidecek)
                         + f"\n\nKoşu: {durum['basla']} (sunucu /opt/firma-kesif, günlük kayıt gunluk.log)")
        if duzelen and not sorun:
            posta_gonder("DijiMagic firma keşfi: düzeldi", "Önceki uyarıdaki sorunlar giderildi; günlük iş normal çalışıyor.")
        json.dump(yeni, open(UYARI_DURUM, "w"), ensure_ascii=False)
        durum["uyari"] = {"gonderilen": len(gidecek), "duzelen": len(duzelen) if not sorun else 0}
    except Exception as e:
        durum["uyari_hatasi"] = f"{type(e).__name__}: {e}"
        print("UYARI GÖNDERİLEMEDİ:", durum["uyari_hatasi"], flush=True)


def calistir(ad, komut, zaman=10800):   # 30 istek ~45 dk sürüyor (site taraması)
    t0 = dt.datetime.now()
    try:
        r = subprocess.run([PY, "-W", "ignore"] + komut, cwd=BURASI, capture_output=True, text=True, timeout=zaman)
        kod, cikti = r.returncode, (r.stdout + r.stderr).strip().splitlines()
    except subprocess.TimeoutExpired as e:
        kod = 124
        cikti = (((e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or ""))
                 .strip().splitlines() + [f"süre sınırı aşıldı ({zaman} sn)"])
    print(f"--- {ad} (çıkış {kod}, {(dt.datetime.now()-t0).seconds} sn)", flush=True)
    for l in cikti[-15:]:
        print("   ", l, flush=True)
    return {"adim": ad, "cikis": kod, "son_satirlar": cikti[-6:],
            "fren": any("DURDU: yeni kişi eklenmez" in l for l in cikti)}


def aylik_istek():
    d = json.load(open(DEFTER))
    return sum(d["aylik"].values()), len(d["biten_sorgu"])


def nobet():
    """Akşam denetimi (cron, hafta içi 17:00): bugünkü koşu hiç başlamadıysa ya da bitmediyse uyarır.
    Günlük iş içe düşüp durum.json yazamadan çökerse (içe aktarma hatası, kilit takılması) bunu yakalar."""
    try:
        d = json.load(open(DURUM))
    except (OSError, ValueError):
        d = {}
    bugun = dt.date.today().isoformat()
    sahte = {"basla": bugun, "adimlar": []}
    if not str(d.get("basla", "")).startswith(bugun) or "bitis" not in d:
        sahte["hata"] = "Bugünkü otomatik koşu başlamadı ya da tamamlanmadı (cron, kilit veya çökme)."
        print(sahte["hata"], flush=True)
    else:
        sahte = d
    # Yalnız koşu-yok durumunu yönetir; koşunun kendi uyarıları gunluk akışında gönderildi.
    if "hata" in sahte and sahte is not d:
        uyar(sahte)


def main():
    if "--nobet" in sys.argv:
        return nobet()
    if os.path.exists(os.path.join(BURASI, "_VPS_YONETIR")) and not os.environ.get("FIRMA_KESIF_SUNUCU"):
        sys.exit("Bu hat sunucuda çalışıyor; yerelde çalıştırılmaz (çift tarama/çift aktarım olur).")
    durum = {"basla": dt.datetime.now().isoformat(timespec="seconds"), "adimlar": []}
    try:
        # 20.12.2026: Ankara ile diğer şehirler aynı gün taranır (Ankara'da kalan sorgular düşük verimli ilçeler).
        # Sıra: Ankara (ANKARA_PAYI) → diğer şehirler (günün kalanı) → hâlâ hak kaldıysa Ankara'ya devam.
        # Her adımdan önce harcanan istek defterden yeniden okunur; günün toplamı GUNLUK_ISTEK'i geçemez.
        once = aylik_istek()[0]
        diger = ["tara_places.py", "--sehir", "Konya,Eskişehir,Afyonkarahisar", "--genis"]
        plan = [("tarama Ankara", ["tara_places.py"], ANKARA_PAYI),
                ("tarama diğer şehirler", diger, None),
                ("tarama Ankara (kalan hak)", ["tara_places.py"], None)]
        for ad, komut, pay in plan:
            kalan = GUNLUK_ISTEK - (aylik_istek()[0] - once)
            if kalan <= 0:
                break
            hak = min(pay, kalan) if pay else kalan
            durum["adimlar"].append(calistir(ad, komut + ["--istek", str(hak)]))
            if any("aylık tavan" in l or "günlük kota" in l for l in durum["adimlar"][-1]["son_satirlar"]):
                break   # aylık tavan ya da Cloud günlük kotası doldu: bugün başka tarama yok
        durum["adimlar"].append(calistir("adres doğrulama", ["dogrula_adaylar.py", "--en-cok", "200"], zaman=7200))
        durum["adimlar"].append(calistir("aktarım", ["aktar_dijimagic.py"]))
        durum["adimlar"].append(calistir("instagram listesi", ["instagram_listesi.py"]))
    except Exception as e:
        durum["hata"] = f"{type(e).__name__}: {e}"
        print("HATA:", durum["hata"], flush=True)
    durum["bitis"] = dt.datetime.now().isoformat(timespec="seconds")
    durum["basarili"] = "hata" not in durum and all(a["cikis"] == 0 for a in durum["adimlar"])
    uyar(durum)
    json.dump(durum, open(DURUM, "w"), ensure_ascii=False, indent=1)
    sys.exit(0 if durum["basarili"] else 1)


if __name__ == "__main__":
    main()
