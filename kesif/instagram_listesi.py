#!/usr/bin/env python3
"""Taramada Instagram hesabı bulunan firmaları tablonun "Instagram DM" sekmesine yazar (14.12.2026).

Owner 14.12.2026: "taramalarda varsa muhakkak firmaların instagram hesapları da alınsın, ben oradan manuel
DM göndereceğim". Kaynak: _places_adaylar.jsonl (e-postalı) + _places_instagram.jsonl (e-postası olmayan).

- Gönderim YAPILMAZ; mesajı Owner elle gönderir.
- Aynı hesap bir kez yazılır. Var olan satırlarda yalnız "E-posta" sütunu güncellenir;
  "DM Gönderildi" ve "Not" sütunlarına dokunulmaz.
- Rehber/site kurucu hesapları ile hastane, kamu kayıtları elenir.
- --kuru: hiçbir yere yazmaz.
"""
import json, os, re, sys
from google.oauth2 import service_account
from googleapiclient.discovery import build

BURASI = os.path.dirname(os.path.abspath(__file__))
ADAY = os.path.join(BURASI, "_places_adaylar.jsonl")
YALNIZ_IG = os.path.join(BURASI, "_places_instagram.jsonl")
AKTARILDI = os.path.join(BURASI, "_places_aktarildi.json")
SID = "11vSrTS4d7Z4x_6z-v5WOFahlkklqPKBvYlB40oeANgM"
SA = os.environ.get("SHEETS_SA_FILE", os.path.expanduser("~/.claude/secrets/lead-crm-bot-key.json"))
SEKME = "Instagram DM"
BASLIK = ["Eklenme", "Firma", "Sektör", "İlçe", "Şehir", "Instagram", "Telefon", "Web Sitesi",
          "E-posta", "DM Gönderildi", "Not"]
GENISLIK = [90, 280, 150, 110, 100, 320, 120, 260, 130, 110, 260]
YASAK = re.compile(r"hastane|medipol|acibadem|medicana|memorial|macfit|medicalpark|doktorsitesi|"
                   r"doktortakvimi|kolayrandevu|clinicspots|gov\.tr|edu\.tr|bel\.tr")
HESAP_DEGIL = {"", "p", "reel", "reels", "explore", "stories", "accounts", "tv", "share", "sharer", "direct",
               "about", "developer", "invites", "instagram", "wix", "wordpress"}


def kullanici(url):
    """Instagram bağlantısından hesap adı; gönderi, paylaşım ve site kurucu bağlantısında boş döner."""
    m = re.search(r"instagram\.com/(?:_u/)?@?([^/?#\s\"']+)", url or "", re.I)
    ad = m.group(1).lower() if m else ""
    if ad in HESAP_DEGIL or not re.fullmatch(r"[a-z0-9._]{2,30}", ad) or YASAK.search(ad):
        return ""
    return ad


def satirlari_oku(yol):
    if not os.path.exists(yol):
        return []
    return [json.loads(l) for l in open(yol, encoding="utf-8") if l.strip()]


def firmalar():
    """Hesap adı → tablo satırı. Aynı hesap birden çok kayıtta geçerse listede olan kayıt önceliklidir."""
    aktarildi = {e.lower() for e in json.load(open(AKTARILDI))} if os.path.exists(AKTARILDI) else set()
    bulunan = {}
    for a in satirlari_oku(ADAY) + satirlari_oku(YALNIZ_IG):
        ad = kullanici(a.get("instagram"))
        if not ad or YASAK.search(a.get("domain", "").lower()):
            continue
        e = a.get("eposta", "").lower()
        durum = "Adres yok" if not e else ("Listede" if e in aktarildi else "Listede değil")
        onceki = bulunan.get(ad)
        if onceki and (onceki["durum"] == "Listede" or durum != "Listede"):
            continue
        bulunan[ad] = {"durum": durum,
                       "satir": [a.get("tarih", ""), a.get("firma") or "@" + ad, a.get("sektor", ""),
                                 a.get("ilce", ""), a.get("sehir", "Ankara"), "https://www.instagram.com/" + ad,
                                 a.get("telefon", ""), a.get("site", ""), durum, False, ""]}
    return bulunan


def sekme_kimligi(api):
    """Sekme yoksa başlığıyla birlikte açar. Tablonun yalnız sekme adları okunur."""
    for s in api.get(spreadsheetId=SID, fields="sheets.properties(sheetId,title)").execute()["sheets"]:
        if s["properties"]["title"] == SEKME:
            return s["properties"]["sheetId"]
    r = api.batchUpdate(spreadsheetId=SID, body={"requests": [{"addSheet": {"properties": {
        "title": SEKME, "gridProperties": {"frozenRowCount": 1, "columnCount": len(BASLIK)}}}}]}).execute()
    kimlik = r["replies"][0]["addSheet"]["properties"]["sheetId"]
    istek = [{"repeatCell": {"range": {"sheetId": kimlik, "startRowIndex": 0, "endRowIndex": 1},
                             "cell": {"userEnteredFormat": {"textFormat": {"bold": True},
                                      "backgroundColor": {"red": 0.91, "green": 0.93, "blue": 0.96}}},
                             "fields": "userEnteredFormat(textFormat,backgroundColor)"}}]
    for i, g in enumerate(GENISLIK):
        istek.append({"updateDimensionProperties": {
            "range": {"sheetId": kimlik, "dimension": "COLUMNS", "startIndex": i, "endIndex": i + 1},
            "properties": {"pixelSize": g}, "fields": "pixelSize"}})
    api.batchUpdate(spreadsheetId=SID, body={"requests": istek}).execute()
    api.values().update(spreadsheetId=SID, range=f"'{SEKME}'!A1", valueInputOption="RAW",
                        body={"values": [BASLIK]}).execute()
    return kimlik


def main():
    kuru = "--kuru" in sys.argv
    if not kuru and os.path.exists(os.path.join(BURASI, "_VPS_YONETIR")) and not os.environ.get("FIRMA_KESIF_SUNUCU"):
        sys.exit("Bu hat sunucuda çalışıyor; yerelde yalnız --kuru çalışır.")
    bulunan = firmalar()
    say = {}
    for f in bulunan.values():
        say[f["durum"]] = say.get(f["durum"], 0) + 1
    print(f"Instagram hesabı olan firma: {len(bulunan)} | e-posta durumu: {say}")
    if kuru:
        return

    c = service_account.Credentials.from_service_account_file(SA, scopes=["https://www.googleapis.com/auth/spreadsheets"])
    api = build("sheets", "v4", credentials=c, cache_discovery=False).spreadsheets()
    kimlik = sekme_kimligi(api)
    mevcut = api.values().get(spreadsheetId=SID, range=f"'{SEKME}'!A2:K").execute().get("values", [])

    var_olan, guncel = set(), []
    for i, r in enumerate(mevcut, start=2):
        ad = kullanici(r[5]) if len(r) > 5 else ""
        if not ad:
            continue
        var_olan.add(ad)
        yeni_durum = bulunan.get(ad, {}).get("durum")
        if yeni_durum and (len(r) < 9 or r[8] != yeni_durum):
            guncel.append({"range": f"'{SEKME}'!I{i}", "values": [[yeni_durum]]})
    if guncel:
        api.values().batchUpdate(spreadsheetId=SID, body={"valueInputOption": "RAW", "data": guncel}).execute()

    yeni = [f["satir"] for ad, f in bulunan.items() if ad not in var_olan]
    if yeni:
        api.values().append(spreadsheetId=SID, range=f"'{SEKME}'!A1:K1", valueInputOption="RAW",
                            insertDataOption="INSERT_ROWS", body={"values": yeni}).execute()
    geri = api.values().get(spreadsheetId=SID, range=f"'{SEKME}'!F2:F").execute().get("values", [])
    tabloda = {kullanici(r[0]) for r in geri if r}
    if geri:
        sutun = {"sheetId": kimlik, "startRowIndex": 1, "endRowIndex": len(geri) + 1,
                 "startColumnIndex": 9, "endColumnIndex": 10}
        api.batchUpdate(spreadsheetId=SID, body={"requests": [
            {"setDataValidation": {"range": sutun, "rule": {"condition": {"type": "BOOLEAN"}}}},
            {"repeatCell": {"range": {"sheetId": kimlik, "startRowIndex": 1, "endRowIndex": len(geri) + 1},
                            "cell": {"userEnteredFormat": {"textFormat": {"bold": False},
                                     "backgroundColor": {"red": 1, "green": 1, "blue": 1}}},
                            "fields": "userEnteredFormat(textFormat.bold,backgroundColor)"}}]}).execute()
    eksik = [ad for ad in bulunan if ad not in tabloda]
    print(f"yeni satır {len(yeni)} | güncellenen {len(guncel)} | tablodan geri okunan {len(tabloda)} hesap "
          f"| eksik {len(eksik)} | sekme gid={kimlik}")
    if eksik:
        sys.exit(f"tabloya yazılamayan hesap var: {len(eksik)}")


if __name__ == "__main__":
    main()
