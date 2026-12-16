#!/usr/bin/env python3
"""Owner'ın verdiği firmaları "Instagram DM" sekmesine mükerrer denetimiyle ekler (16.12.2026).

Owner 16.12.2026: "Bu firmaları tekrardan sana verdiğimde bunların zaten listede olup mesaj gönderilip
gönderilmediğini teyit edeceksin... Daha önce gönderilmiştir diye bir uyarı verecek... bu firmalar eklenmeyecek."

GİRDİ: metin dosyası, satır başına  `Firma ; Instagram bağlantısı ; Sektör ; İlçe ; Şehir ; Web ; Telefon ; E-posta durumu`
       (yalnız ilk iki alan zorunlu; Instagram bağlantısı, @hesap ya da hesap adı olabilir)
ÇIKTI: her firma için
       DAHA ÖNCE GÖNDERİLDİ  sekmede var, DM Gönderildi işaretli → EKLENMEZ (tarih gösterilir)
       ZATEN LİSTEDE         sekmede var, DM henüz gönderilmedi → EKLENMEZ
       EKLENDİ / EKLENİRDİ   yeni hesap → izlenen bağlantıyla eklenir, geri okunur
       GEÇERSİZ              Instagram hesabı çıkarılamadı
--kuru: yalnız rapor, tabloya yazmaz.
Sekme tablonun kendisidir (tek doğru kaynak); sunucudaki günlük koşu da aynı sekmeyle karşılaştırır.
"""
import datetime as dt, os, re, sys
from google.oauth2 import service_account
from googleapiclient.discovery import build
import ig_baglanti as ib

SA = os.environ.get("SHEETS_SA_FILE", os.path.expanduser("~/.claude/secrets/lead-crm-bot-key.json"))


def oku(yol):
    out = []
    for satir in open(yol, encoding="utf-8"):
        satir = satir.strip()
        if not satir or satir.startswith("#"):
            continue
        p = [x.strip() for x in re.split(r"[;\t]", satir)] + [""] * 8
        out.append({"firma": p[0], "ig": p[1], "sektor": p[2], "ilce": p[3], "sehir": p[4] or "Ankara",
                    "site": p[5], "telefon": p[6], "eposta": p[7]})
    return out


def main():
    yol = next((a for a in sys.argv[1:] if not a.startswith("--")), None)
    if not yol:
        sys.exit("kullanım: ig_ekle.py <girdi.txt> [--kuru]")
    kuru = "--kuru" in sys.argv
    c = service_account.Credentials.from_service_account_file(SA, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    api = build("sheets", "v4", credentials=c, cache_discovery=False).spreadsheets()
    sekme = ib.sekme_oku(api)
    bugun = dt.date.today().isoformat()
    rapor, yeni, gorulen = [], [], set()
    for k in oku(yol):
        ad = ib.kullanici(k["ig"])
        if not ad:
            rapor.append((k, "", "GEÇERSİZ", "Instagram hesabı çıkarılamadı"))
        elif ad in sekme:
            s = sekme[ad]
            if s["gonderildi"]:
                rapor.append((k, ad, "DAHA ÖNCE GÖNDERİLDİ", f"{s['tarih'] or 'tarih yok'} · satır {s['satir']} · eklenmedi"))
            else:
                rapor.append((k, ad, "ZATEN LİSTEDE", f"DM bekliyor · satır {s['satir']} · eklenmedi"))
        elif ad in gorulen:
            rapor.append((k, ad, "GİRDİDE TEKRAR", "eklenmedi"))
        else:
            gorulen.add(ad)
            yeni.append([bugun, k["firma"] or "@" + ad, k["sektor"], k["ilce"], k["sehir"],
                         "https://www.instagram.com/" + ad, k["telefon"], k["site"], k["eposta"], False, "", ""])
            rapor.append((k, ad, "EKLENİRDİ" if kuru else "EKLENDİ", ""))

    if yeni and not kuru:
        r = api.values().append(spreadsheetId=ib.SID, range=f"'{ib.SEKME}'!A1:L1", valueInputOption="RAW",
                                insertDataOption="INSERT_ROWS", body={"values": yeni}).execute(num_retries=5)
        kimlik = next(s["properties"]["sheetId"] for s in api.get(spreadsheetId=ib.SID, fields="sheets.properties(sheetId,title)")
                      .execute(num_retries=5)["sheets"] if s["properties"]["title"] == ib.SEKME)
        bas, son = (int(x) for x in re.findall(r"(\d+)", r["updates"]["updatedRange"].split("!")[1])[:2])
        api.batchUpdate(spreadsheetId=ib.SID, body={"requests": [{"setDataValidation": {
            "range": {"sheetId": kimlik, "startRowIndex": bas - 1, "endRowIndex": son,
                      "startColumnIndex": 9, "endColumnIndex": 10},
            "rule": {"condition": {"type": "BOOLEAN"}}}}]}).execute(num_retries=5)
        _, izlenmeyen = ib.baglantilari_izle(api)
        geri = ib.sekme_oku(api)
        eklenen = [ad for ad in gorulen if ad in geri and ib.izleniyor_mu(geri[ad]["formul"], ad)
                   and not geri[ad]["gonderildi"]]
        print(f"GERİ OKUNAN: {len(eklenen)}/{len(gorulen)} hesap sekmede, izlenen bağlantıyla | izlenmeyen {len(izlenmeyen)}")
    for k, ad, durum, ayr in rapor:
        print(f"  {durum:21} {k['firma'][:40]:40} @{ad:28} {ayr}")
    print(f"girdi {len(rapor)} | yeni {len(yeni)} | daha önce gönderilen "
          f"{sum(1 for r in rapor if r[2] == 'DAHA ÖNCE GÖNDERİLDİ')} | listede bekleyen {sum(1 for r in rapor if r[2] == 'ZATEN LİSTEDE')}")


if __name__ == "__main__":
    main()
