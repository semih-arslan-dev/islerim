# -*- coding: utf-8 -*-
"""İşlerim - günlük iş kaydı, haftalık ve aylık rapor.

Yalnızca Python standart kütüphanesi kullanır. Hiçbir veri internete gönderilmez.
Veriler: Belgeler\\Islerim\\islerim.db   Raporlar: Belgeler\\Islerim\\Raporlar
"""
import ctypes
import io
import json
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.sax.saxutils import escape
from types import SimpleNamespace

import moduller

APP_NAME = "İşlerim"
VERSION = "3.2"
HERE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


def documents_dir():
    buf = ctypes.create_unicode_buffer(520)
    ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)
    return buf.value or os.path.expanduser("~")


DATA_DIR = os.environ.get("ISLERIM_DIR") or os.path.join(documents_dir(), "Islerim")
DB_FILE = os.path.join(DATA_DIR, "islerim.db")
REPORT_DIR = os.path.join(DATA_DIR, "Raporlar")
BACKUP_DIR = os.path.join(DATA_DIR, "Yedekler")
EK_DIR = os.path.join(DATA_DIR, "Ekler")
RESIM = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp"}
# Çift tıklanınca program çalıştıran türler ek olarak alınmaz
YASAK_EK = {"exe", "com", "bat", "cmd", "ps1", "psm1", "vbs", "vbe", "js", "jse", "wsf", "wsh", "hta", "scr", "msi", "msp", "lnk", "url",
            "pif", "cpl", "reg", "jar", "py", "pyw", "appref-ms", "application", "chm", "scf", "msc", "inf"}
PORT_FILE = os.path.join(DATA_DIR, "calisiyor.json")
TOKEN = secrets.token_urlsafe(18)

DURUMLAR = ["Tamamlandı", "Devam Ediyor", "Beklemede"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
FIELDS = ("tarih", "birim", "kisi", "yapilan", "durum", "ekran", "aciklama", "sure", "bitis", "termin", "rutin", "oncelik")
AYARLAR = ("ad", "departman", "firma", "tema", "krono", "gizle")


def norm(s):
    """Türkçe harf ve büyük/küçük farkını yok sayan karşılaştırma anahtarı."""
    s = str(s or "").replace("İ", "i").replace("I", "i").lower().replace("̇", "")
    return " ".join(s.translate(str.maketrans("ıçğöşüâîû", "icgosuaiu")).split())


def tr_date(iso, gun=False):
    d = date.fromisoformat(iso)
    return f"{d.day} {AYLAR[d.month - 1]} {d.year}" + (f" {GUNLER[d.weekday()]}" if gun else "")


def fmt_sure(dk):
    dk = int(dk or 0)
    s, d = divmod(dk, 60)
    return " ".join(x for x in (f"{s} sa" if s else "", f"{d} dk" if d else "") if x) or "-"


def parse_durum(s):
    n = norm(s)
    if n.startswith(("tamam", "bitti", "kapan")):
        return DURUMLAR[0]
    if n.startswith("bekle"):
        return DURUMLAR[2]
    return DURUMLAR[1]


# ------------------------------------------------------------------ veri
class Store(moduller.Moduller):
    def __init__(self):
        os.makedirs(DATA_DIR, exist_ok=True)
        self.lock = threading.RLock()
        self.backup()
        self.db = sqlite3.connect(DB_FILE, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.migrate()

    def migrate(self):
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS isler(
                id INTEGER PRIMARY KEY AUTOINCREMENT, tarih TEXT NOT NULL, birim TEXT DEFAULT '', kisi TEXT DEFAULT '',
                yapilan TEXT NOT NULL, durum TEXT NOT NULL, ekran TEXT DEFAULT '', aciklama TEXT DEFAULT '',
                sure INTEGER DEFAULT 0, bitis TEXT DEFAULT '')""")
            self.db.execute("CREATE INDEX IF NOT EXISTS ix_tarih ON isler(tarih)")
            eski = {r["name"] for r in self.db.execute("PRAGMA table_info(isler)")}
            if "termin" not in eski:
                self.db.execute("ALTER TABLE isler ADD COLUMN termin TEXT DEFAULT ''")
            if "rutin" not in eski:
                self.db.execute("ALTER TABLE isler ADD COLUMN rutin INTEGER DEFAULT 0")
            if "oncelik" not in eski:
                self.db.execute("ALTER TABLE isler ADD COLUMN oncelik INTEGER DEFAULT 0")
            self.db.execute("CREATE TABLE IF NOT EXISTS takip(id INTEGER PRIMARY KEY AUTOINCREMENT, is_id INTEGER, tarih TEXT, metin TEXT)")
            self.db.execute("DELETE FROM takip WHERE is_id NOT IN (SELECT id FROM isler)")  # silinmiş işlerin notları
            self.db.execute("CREATE TABLE IF NOT EXISTS ek(id INTEGER PRIMARY KEY AUTOINCREMENT, is_id INTEGER, ad TEXT, tarih TEXT)")
            # Dosyanın kendisi klasörde kalır: eski bir yedeğe dönülürse ek de geri gelir
            self.db.execute("""CREATE TABLE IF NOT EXISTS rutinler(id INTEGER PRIMARY KEY AUTOINCREMENT, yapilan TEXT NOT NULL,
                birim TEXT DEFAULT '', kisi TEXT DEFAULT '', ekran TEXT DEFAULT '', sure INTEGER DEFAULT 0, siklik TEXT NOT NULL)""")
            self.db.execute("CREATE TABLE IF NOT EXISTS rutin_atla(rutin INTEGER, tarih TEXT, PRIMARY KEY(rutin,tarih))")
            self.db.execute("CREATE TABLE IF NOT EXISTS ayar(ad TEXT PRIMARY KEY, deger TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS rapor_notu(donem TEXT PRIMARY KEY, notu TEXT, plan TEXT)")
            self.migrate_modules()

    @staticmethod
    def backup():
        """Günde bir kez yedek alır, son 20 yedeği tutar."""
        if not os.path.isfile(DB_FILE):
            return
        os.makedirs(BACKUP_DIR, exist_ok=True)
        hedef = os.path.join(BACKUP_DIR, f"islerim_{date.today():%Y-%m-%d}.db")
        if os.path.exists(hedef):
            # Sürüm geçişinden hemen önceki hali, o gün yedek alınmış olsa da ayrıca sakla
            c = sqlite3.connect(DB_FILE)
            try:
                guncel = any(r[1] == "uid" for r in c.execute("PRAGMA table_info(isler)"))
            finally:
                c.close()
            if guncel:
                return
            hedef = os.path.join(BACKUP_DIR, f"guncelleme-oncesi_{datetime.now():%Y-%m-%d_%H%M%S}.db")
        a, b = sqlite3.connect(DB_FILE), sqlite3.connect(hedef)
        try:
            a.backup(b)
        finally:
            a.close()
            b.close()
        eski = sorted(f for f in os.listdir(BACKUP_DIR) if re.fullmatch(r"islerim_\d{4}-\d\d-\d\d\.db", f))[:-20]
        for f in eski:
            os.remove(os.path.join(BACKUP_DIR, f))

    def all(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM isler ORDER BY tarih DESC, id")]

    def settings(self):
        with self.lock:
            s = {r["ad"]: r["deger"] for r in self.db.execute("SELECT * FROM ayar")}
        return {k: s.get(k, "") for k in AYARLAR}

    def save_settings(self, d):
        with self.lock, self.db:
            for k in AYARLAR:
                if k in d:
                    self.db.execute("INSERT OR REPLACE INTO ayar VALUES(?,?)", (k, str(d[k]).strip()))

    @staticmethod
    def clean(d):
        r = {k: str(d.get(k) or "").strip() for k in FIELDS}
        if not r["yapilan"]:
            raise ValueError("Yapılan iş boş olamaz.")
        try:
            r["tarih"] = date.fromisoformat(r["tarih"]).isoformat()
            for k in ("bitis", "termin"):
                if r[k]:
                    r[k] = date.fromisoformat(r[k]).isoformat()
        except ValueError:
            raise ValueError("Tarih geçerli değil.")
        r["durum"] = parse_durum(r["durum"])
        try:
            r["sure"] = max(0, int(float(r["sure"] or 0)))
        except ValueError:
            raise ValueError("Süre geçerli değil.")
        r["rutin"] = int(r["rutin"] or 0)
        r["oncelik"] = max(-1, min(1, int(r["oncelik"] or 0)))
        r["bitis"] = max(r["bitis"] or r["tarih"], r["tarih"]) if r["durum"] == DURUMLAR[0] else ""
        return r

    def save(self, d):
        r = self.clean(d)
        with self.lock, self.db:
            for k in ("birim", "kisi"):  # "muhasebe" yazılınca kayıtlardaki "Muhasebe" yazımını kullan
                if r[k] and r[k][0].islower():
                    r[k] = next((x[0] for x in self.db.execute(f"SELECT DISTINCT {k} FROM isler WHERE {k}<>''")
                                 if x[0][0].isupper() and norm(x[0]) == norm(r[k])), r[k])
            if d.get("id"):
                cur = self.db.execute(f"UPDATE isler SET {','.join(k + '=:' + k for k in FIELDS)} WHERE id=:id",
                                      {**r, "id": int(d["id"])})
                if not cur.rowcount:
                    raise ValueError("Bu kayıt bulunamadı.")
                return int(d["id"])
            return self.db.execute(f"INSERT INTO isler({','.join(FIELDS)}) VALUES({','.join(':' + k for k in FIELDS)})",
                                   r).lastrowid

    def delete(self, i):
        with self.lock, self.db:
            self.db.execute("DELETE FROM isler WHERE id=?", (int(i),))

    def put_back(self, rows):
        """Geri al: verilen işleri aynı numarayla eski hallerine döndürür (silinmişse yeniden ekler)."""
        with self.lock, self.db:
            for d in rows:
                self.db.execute(f"INSERT OR REPLACE INTO isler(id,uid,ekleyen,{','.join(FIELDS)}) VALUES(:id,:uid,:ekleyen,{','.join(':' + k for k in FIELDS)})",
                                {**self.clean(d), "id": int(d["id"]), "uid": str(d.get("uid") or ""), "ekleyen": str(d.get("ekleyen") or "")})

    def bulk(self, ids, islem, deger, bitis=""):
        ids = [int(i) for i in ids]
        bugun = date.fromisoformat(bitis).isoformat() if bitis else date.today().isoformat()
        with self.lock, self.db:
            for i in ids:
                if islem == "sil":
                    self.db.execute("DELETE FROM isler WHERE id=?", (i,))
                elif islem == "durum" and deger in DURUMLAR:
                    if deger == DURUMLAR[0]:
                        self.db.execute("UPDATE isler SET durum=?, bitis=CASE WHEN bitis<>'' THEN bitis ELSE max(tarih,?) END WHERE id=?",
                                        (deger, bugun, i))
                    else:
                        self.db.execute("UPDATE isler SET durum=?, bitis='' WHERE id=?", (deger, i))
                elif islem == "gununde":  # her iş kendi tarihinde bitmiş sayılır
                    self.db.execute("UPDATE isler SET durum=?, bitis=tarih WHERE id=?", (DURUMLAR[0], i))
                elif islem == "birim":
                    self.db.execute("UPDATE isler SET birim=? WHERE id=?", (str(deger).strip(), i))
                elif islem == "oncelik":
                    self.db.execute("UPDATE isler SET oncelik=? WHERE id=?", (max(-1, min(1, int(deger))), i))
                else:
                    raise ValueError("Bu toplu işlem yapılamadı.")

    def rename(self, alan, eski, yeni):
        if alan not in ("birim", "kisi"):
            raise ValueError("Geçersiz alan.")
        yeni, n = str(yeni).strip(), 0
        if not yeni:
            raise ValueError("Yeni ad boş olamaz.")
        with self.lock, self.db:
            for t in ("isler", "rutinler"):
                for r in self.db.execute(f"SELECT id,{alan} ad FROM {t}").fetchall():
                    if norm(r["ad"]) == norm(eski):
                        self.db.execute(f"UPDATE {t} SET {alan}=? WHERE id=?", (yeni, r["id"]))
                        n += t == "isler"
        return n

    def follow(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM takip ORDER BY tarih,id")]

    def add_follow(self, is_id, metin):
        metin = str(metin).strip()
        if not metin:
            raise ValueError("Takip notu boş olamaz.")
        with self.lock, self.db:
            self.db.execute("INSERT INTO takip(is_id,tarih,metin) VALUES(?,?,?)", (int(is_id), date.today().isoformat(), metin))

    def delete_follow(self, i):
        with self.lock, self.db:
            self.db.execute("DELETE FROM takip WHERE id=?", (int(i),))

    def files(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM ek ORDER BY id")]

    def file_path(self, i):
        with self.lock:
            e = self.db.execute("SELECT * FROM ek WHERE id=?", (int(i),)).fetchone()
        if not e:
            raise ValueError("Bu ek bulunamadı.")
        return os.path.join(self.file_dir(e["tur"], e["is_id"]), e["ad"])

    @staticmethod
    def file_dir(tur, i):
        return os.path.join(EK_DIR, str(i) if tur == "is" else f"{tur}-{i}")

    def add_file(self, is_id, ad, data, tur="is"):
        if tur not in moduller.EK_TABLO:
            raise ValueError("Geçersiz bölüm.")
        is_id = int(is_id)
        ad = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", os.path.basename(str(ad))).strip(". ")
        kok, uz = os.path.splitext(ad)
        kok, uz = kok[:90].strip() or "dosya", uz[:12]
        if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", kok):
            kok = "_" + kok
        if uz[1:].lower() in YASAK_EK:
            raise ValueError("Program veya betik dosyaları eklenemez.")
        if not data:
            raise ValueError("Dosya boş.")
        with self.lock:
            if not self.db.execute(f"SELECT 1 FROM {moduller.EK_TABLO[tur]} WHERE id=?", (is_id,)).fetchone():
                raise ValueError("Bu kayıt bulunamadı.")
            klasor = self.file_dir(tur, is_id)
            os.makedirs(klasor, exist_ok=True)
            n = 1
            while True:
                ad = kok + (f" ({n})" if n > 1 else "") + uz
                try:
                    with open(os.path.join(klasor, ad), "xb") as f:
                        f.write(data)
                    break
                except FileExistsError:
                    n += 1
            with self.db:
                self.db.execute("INSERT INTO ek(is_id,ad,tarih,tur) VALUES(?,?,?,?)", (is_id, ad, date.today().isoformat(), tur))

    def delete_file(self, i):
        yol = self.file_path(i)
        with self.lock, self.db:
            self.db.execute("DELETE FROM ek WHERE id=?", (int(i),))
        try:
            os.remove(yol)
        except FileNotFoundError:
            pass
        except PermissionError:
            raise ValueError("Ek listeden çıkarıldı ama dosya başka bir programda açık olduğu için silinemedi.")

    def copy_to(self, ad):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        with self.lock:
            b = sqlite3.connect(os.path.join(BACKUP_DIR, ad))
            try:
                self.db.backup(b)
            finally:
                b.close()

    @staticmethod
    def backups():
        l = []
        for f in (os.listdir(BACKUP_DIR) if os.path.isdir(BACKUP_DIR) else []):
            if not f.endswith(".db"):
                continue
            yol = os.path.join(BACKUP_DIR, f)
            c = None
            try:
                c = sqlite3.connect("file:///" + urllib.parse.quote(yol.replace("\\", "/"), safe="/:") + "?mode=ro", uri=True)
                n = c.execute("SELECT count(*) FROM isler").fetchone()[0]
            except sqlite3.Error:
                continue  # bozuk ya da başka bir veritabanı
            finally:
                if c:
                    c.close()
            t = os.path.getmtime(yol)
            l.append({"ad": f, "zaman": datetime.fromtimestamp(t).strftime("%d.%m.%Y %H:%M"), "adet": n, "s": t})
        return sorted(l, key=lambda x: -x["s"])

    def restore(self, ad):
        if ad not in [b["ad"] for b in self.backups()]:
            raise ValueError("Bu yedek bulunamadı veya okunamıyor.")
        with self.lock:
            self.copy_to(f"geri-yukleme-oncesi_{datetime.now():%Y-%m-%d_%H%M%S}.db")
            a = sqlite3.connect(os.path.join(BACKUP_DIR, ad))
            try:
                a.backup(self.db)
            finally:
                a.close()
            self.migrate()

    def routines(self):
        with self.lock:
            return {"rutinler": [dict(r) for r in self.db.execute("SELECT * FROM rutinler ORDER BY id")],
                    "atlanan": [[r["rutin"], r["tarih"]] for r in self.db.execute("SELECT * FROM rutin_atla")]}

    def save_routine(self, d):
        """siklik: 'h:0,2,4' haftanın günleri (0 = Pazartesi), 'a:15' ayın günü."""
        r = {k: str(d.get(k) or "").strip() for k in ("yapilan", "birim", "kisi", "ekran", "siklik")}
        if not r["yapilan"]:
            raise ValueError("Rutin işin adı boş olamaz.")
        if not re.fullmatch(r"h:[0-6](,[0-6])*|a:([1-9]|[12]\d|3[01])", r["siklik"]):
            raise ValueError("Rutin iş için en az bir gün seçin.")
        try:
            r["sure"] = max(0, int(float(d.get("sure") or 0)))
        except ValueError:
            raise ValueError("Süre geçerli değil.")
        with self.lock, self.db:
            if d.get("id"):
                self.db.execute(f"UPDATE rutinler SET {','.join(k + '=:' + k for k in r)} WHERE id=:id", {**r, "id": int(d["id"])})
            else:
                self.db.execute(f"INSERT INTO rutinler({','.join(r)}) VALUES({','.join(':' + k for k in r)})", r)

    def delete_routine(self, i):
        with self.lock, self.db:  # bu rutinden yazılmış işler kalır
            self.db.execute("DELETE FROM rutinler WHERE id=?", (int(i),))
            self.db.execute("DELETE FROM rutin_atla WHERE rutin=?", (int(i),))

    def skip_routine(self, i, tarih, geri=False):
        tarih = date.fromisoformat(tarih).isoformat()
        with self.lock, self.db:
            self.db.execute("DELETE FROM rutin_atla WHERE rutin=? AND tarih=?" if geri else
                            "INSERT OR IGNORE INTO rutin_atla VALUES(?,?)", (int(i), tarih))

    def note(self, donem):
        with self.lock:
            r = self.db.execute("SELECT notu,plan FROM rapor_notu WHERE donem=?", (donem,)).fetchone()
        return {"notu": r["notu"], "plan": r["plan"]} if r else {"notu": "", "plan": ""}

    def save_note(self, donem, notu, plan):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO rapor_notu VALUES(?,?,?)", (donem, notu.strip(), plan.strip()))

    def import_rows(self, rows):
        with self.lock:
            mevcut = self.all()
            anahtar = {(r["tarih"], norm(r["kisi"]), norm(r["yapilan"])): r for r in mevcut}
            # "muhasebe" ile "Muhasebe" iki ayrı birim olmasın
            yazim = {k: {} for k in ("birim", "kisi")}
            for r in mevcut + rows:
                for k in yazim:
                    v = r.get(k) or ""
                    if v and (norm(v) not in yazim[k] or (v[0].isupper() and not yazim[k][norm(v)][0].isupper())):
                        yazim[k][norm(v)] = v
            yeni = atlanan = guncel = 0
            for r in rows:
                key = (r["tarih"], norm(r.get("kisi")), norm(r["yapilan"]))
                if key in anahtar:
                    e = anahtar[key]
                    if r["durum"] == DURUMLAR[0] and e["durum"] != DURUMLAR[0]:
                        e.update(durum=DURUMLAR[0], bitis=e["tarih"])  # dosyalardan birinde bitmişse iş bitmiştir
                        self.save(e)
                        guncel += 1
                    else:
                        atlanan += 1
                    continue
                anahtar[key] = r
                for k in yazim:
                    r[k] = yazim[k].get(norm(r.get(k)), r.get(k) or "")
                r["id"] = self.save(r)
                yeni += 1
        return {"yeni": yeni, "atlanan": atlanan, "guncel": guncel}


# ------------------------------------------------------------------ dönem ve rapor
def period(tur, ref, bas=None, son=None):
    d = date.fromisoformat(ref)
    if tur == "ay":
        b = d.replace(day=1)
        s = (b + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        return b, s, f"{AYLAR[b.month - 1]} {b.year}", "AYLIK ÇALIŞMA RAPORU"
    if tur == "ozel":
        b, s = date.fromisoformat(bas), date.fromisoformat(son)
        if b > s:
            b, s = s, b
        return b, s, f"{tr_date(b.isoformat())} – {tr_date(s.isoformat())}", "ÇALIŞMA RAPORU"
    b = d - timedelta(days=d.weekday())
    s = b + timedelta(days=6)
    ilk = str(b.day) + ("" if b.month == s.month else f" {AYLAR[b.month - 1]}") + ("" if b.year == s.year else f" {b.year}")
    return b, s, f"{ilk} – {tr_date(s.isoformat())}", "HAFTALIK ÇALIŞMA RAPORU"


def in_period(r, bi, si):
    """Dönemde yazılan ya da önceden yazılıp dönemde tamamlanan iş."""
    return bi <= r["tarih"] <= si or (r["tarih"] < bi and r["durum"] == DURUMLAR[0] and bi <= r["bitis"] <= si)


def previous_totals(tumu, tur, b, s):
    son = b - timedelta(days=1)
    bas = son.replace(day=1) if tur == "ay" else son - (s - b)
    bi, si = bas.isoformat(), son.isoformat()
    l = [r for r in tumu if in_period(r, bi, si)]
    return {"toplam": len(l), "tamam": sum(r["durum"] == DURUMLAR[0] and r["bitis"] <= si for r in l), "sure": sum(r["sure"] for r in l)}


def logo_path():
    return next((y for y in (os.path.join(DATA_DIR, "logo" + u) for u in (".png", ".jpg")) if os.path.isfile(y)), None)


def image_size(d):
    """PNG ya da JPEG genişliği ve yüksekliği; tanınmazsa None."""
    if d[:8] == b"\x89PNG\r\n\x1a\n" and len(d) > 24:
        return int.from_bytes(d[16:20], "big"), int.from_bytes(d[20:24], "big")
    if d[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(d):
            if d[i] != 0xFF:
                return None
            k = d[i + 1]
            if k == 0xFF:
                i += 1
                continue
            if 0xC0 <= k <= 0xCF and k not in (0xC4, 0xC8, 0xCC):
                return int.from_bytes(d[i + 7:i + 9], "big"), int.from_bytes(d[i + 5:i + 7], "big")
            i += 2 + int.from_bytes(d[i + 2:i + 4], "big")
    return None


def save_logo(d):
    if d:
        b = image_size(d)
        if not b or not b[0] or not b[1]:
            raise ValueError("Logo için PNG veya JPG resim seçin.")
        if len(d) > 5_000_000:
            raise ValueError("Logo 5 MB'tan küçük olmalı.")
    for u in (".png", ".jpg"):
        try:
            os.remove(os.path.join(DATA_DIR, "logo" + u))
        except FileNotFoundError:
            pass
    if d:
        with open(os.path.join(DATA_DIR, "logo" + (".png" if d[:1] == b"\x89" else ".jpg")), "wb") as f:
            f.write(d)


def load_logo(w, h):
    """(uzantı, veri, genişlik, yükseklik): w x h pikselin içine sığdırılmış, EMU cinsinden."""
    y = logo_path()
    return fit_image(y, w, h) if y else None


def fit_image(y, w, h):
    try:
        with open(y, "rb") as f:
            d = f.read()
    except OSError:
        return None
    b = image_size(d)
    if not b:
        return None
    if not b or not b[0] or not b[1]:
        return None
    k = min(w / b[0], h / b[1], 4 if "logo" in os.path.basename(y) else 1)  # ekran görüntüsünü büyütme
    return "png" if d[:1] == b"\x89" else "jpg", d, int(b[0] * k * 9525), int(b[1] * k * 9525)


def inline_image(r, rid, n, ad="Ekran görüntüsü"):
    """Word paragrafına konacak resim."""
    return ('<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing">'
            f'<wp:extent cx="{r[2]}" cy="{r[3]}"/><wp:docPr id="{n}" name="Resim {n}" descr="{ad}"/><a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
            f'xmlns:r="{OD}">{picture(r, "pic", rid)}</pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')


def picture(logo, ek="", rid="rIdLogo"):
    return ('<{0}:nvPicPr><{0}:cNvPr id="2" name="Logo" descr="Firma logosu"/><{0}:cNvPicPr/></{0}:nvPicPr><{0}:blipFill><a:blip r:embed="{3}"/>'
            '<a:stretch><a:fillRect/></a:stretch></{0}:blipFill><{0}:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{1}" cy="{2}"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></{0}:spPr>').format(ek, logo[2], logo[3], rid)


def dagilim(isler, k):
    m = {}
    for r in isler:
        if r[k]:
            e = m.setdefault(norm(r[k]), [r[k], 0, 0])
            if r[k][0].isupper() and not e[0][0].isupper():
                e[0] = r[k]
            e[1] += 1
            e[2] += r["sure"]
    return [{"ad": a, "adet": n, "sure": t} for a, n, t in sorted(m.values(), key=lambda x: (-x[1], norm(x[0])))]


def build_list(store, ids):
    """Tüm işler sayfasında süzülmüş listenin Excel'i."""
    ids = {int(i) for i in ids}
    l = sorted((r for r in store.all() if r["id"] in ids), key=lambda r: (r["tarih"], r["id"]))
    if not l:
        raise ValueError("Aktarılacak iş yok.")
    takip = {}
    for t in store.follow():
        takip.setdefault(t["is_id"], []).append(t)
    for r in l:
        r["gun"] = GUNLER[date.fromisoformat(r["tarih"]).weekday()]
        r["takip"] = takip.get(r["id"], [])
    return {"baslik": f"{len(l)} iş", "tur_adi": "İŞ LİSTESİ", "bas": l[0]["tarih"], "son": l[-1]["tarih"], "toplam": len(l),
            "sayilar": {d: sum(r["durum"] == d for r in l) for d in DURUMLAR}, "sure": sum(r["sure"] for r in l), "isler": l,
            "devreden": [], "onceki_donem": None, "gizle": [], "birimler": dagilim(l, "birim"), "kisiler": dagilim(l, "kisi"),
            "notu": "", "plan": "", "ayar": store.settings()}


def not_takip(r):
    """Not alanı ile tarihli takip notları, her biri kendi satırında."""
    return "\n".join(([r["aciklama"]] if r["aciklama"] else [])
                     + [f"{date.fromisoformat(t['tarih']):%d.%m.%Y}: {t['metin']}" for t in r["takip"]])


def build_report(store, q):
    b, s, baslik, tur_adi = period(q.get("tur", "hafta"), q.get("ref") or date.today().isoformat(), q.get("bas"), q.get("son"))
    bi, si = b.isoformat(), s.isoformat()
    tumu = sorted(store.all(), key=lambda r: (r["tarih"], r["id"]))
    suz = {k: q[k] for k in ("birim", "kisi") if q.get(k)}
    for k, v in suz.items():
        tumu = [r for r in tumu if norm(r[k]) == norm(v)]
    if suz:
        baslik += " · " + " · ".join(next((r[k] for r in tumu if r[k]), v) for k, v in suz.items())
    gizle = set(store.settings()["gizle"].split(","))
    if "sure" in gizle:
        for r in tumu:
            r["sure"] = 0
    takip = {}
    for t in store.follow():
        if t["tarih"] <= si and "takip" not in gizle:
            takip.setdefault(t["is_id"], []).append(t)
    onceki = previous_totals(tumu, q.get("tur", "hafta"), b, s)
    # İlk kayıttan bugüne kadar, dönem içinde hiç iş yazılmamış hafta içi günler
    dolu = {r["tarih"] for r in tumu}
    bos, g = [], max(b, date.fromisoformat(tumu[0]["tarih"])) if tumu else s + timedelta(days=1)
    while not suz and g <= min(s, date.today()):
        if g.weekday() < 5 and g.isoformat() not in dolu:
            bos.append(g.isoformat())
        g += timedelta(days=1)
    icinde, devreden = [], []
    for r in tumu:
        if r["tarih"] > si:
            continue
        # Dönem bittikten sonra tamamlanan iş, o dönemin raporunda hâlâ açıktır.
        if r["durum"] == DURUMLAR[0] and r["bitis"] > si:
            r["durum"] = DURUMLAR[1]
            r["bitis"] = ""
        r["takip"] = takip.get(r["id"], [])
        r["gun"] = GUNLER[date.fromisoformat(r["tarih"]).weekday()]
        r["onceki"] = r["tarih"] < bi
        if not r["onceki"] or (r["durum"] == DURUMLAR[0] and r["bitis"] >= bi):
            icinde.append(r)
        elif r["durum"] != DURUMLAR[0]:
            devreden.append(r)

    donem = f"{q.get('tur', 'hafta')}:{bi}:{si}" + "".join(f":{k}={norm(v)}" for k, v in suz.items())
    return {"baslik": baslik, "tur_adi": tur_adi, "bas": bi, "son": si, "donem": donem,
            "toplam": len(icinde), "sayilar": {d: sum(r["durum"] == d for r in icinde) for d in DURUMLAR},
            "sure": sum(r["sure"] for r in icinde), "isler": icinde, "devreden": [] if "devreden" in gizle else devreden, "gizle": sorted(gizle),
            "onceki_donem": None if "onceki" in gizle else onceki, "bos_gunler": bos, "toplantilar": [] if suz or "toplanti" in gizle else store.meetings_in(bi, si),
            "birimler": [] if "dagilim" in gizle else dagilim(icinde, "birim"),
            "kisiler": [] if "dagilim" in gizle else dagilim(icinde, "kisi"), **store.note(donem), "ayar": store.settings()}


# ------------------------------------------------------------------ Excel okuma
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def to_date(v):
    v = str(v or "").strip()
    if re.fullmatch(r"\d{5}(\.\d+)?", v):
        return (date(1899, 12, 30) + timedelta(days=int(float(v)))).isoformat()
    m = re.match(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", v)
    try:
        if m:
            return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        return date.fromisoformat(v[:10]).isoformat()
    except ValueError:
        return ""


def head_key(h):
    h = re.sub(r"[^a-z ]", " ", norm(h).replace("_", " "))
    h = " ".join(h.split())
    for k, pat in (("yapilan", r"^yapilan|^konu$|^is$|^gorev"), ("tarih", r"^(olusturma )?tarihi?$"),
                   ("birim", r"^birim|^departman"), ("kisi", r"^kisi|^talep eden"), ("durum", r"^durum"),
                   ("termin", r"^termin|^planlanan tarih|^vade"),
                   ("ekran", r"^erp|^ekran|^modul"), ("aciklama", r"^not|^aciklama"), ("sure", r"^sure")):
        if re.search(pat, h):
            return k
    return None


def read_xlsx(data, anahtar=None, gerekli=("tarih", "yapilan")):
    """Başlığında gerekli sütunlar (işler için 'Tarih' ve 'Yapılan İş') bulunan her sayfayı okur. Boş tarih, üstteki satırın tarihidir."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        names = set(z.namelist())
        ss = []
        if "xl/sharedStrings.xml" in names:
            ss = ["".join(t.text or "" for t in si.iter(NS + "t")) for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        rel = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        sheets = [(s.get("name"), rel[s.get(RNS + "id")]) for s in ET.fromstring(z.read("xl/workbook.xml")).iter(NS + "sheet")]
    except (zipfile.BadZipFile, KeyError, ET.ParseError):
        raise ValueError("Bu dosya okunamadı. .xlsx biçiminde bir Excel dosyası seçin.")
    out, sayfalar = [], []
    for ad, target in sheets:
        yol = target.lstrip("/") if target.startswith("/") else "xl/" + target
        if yol not in names:
            continue
        cols, son_tarih, n = None, "", 0
        for row in ET.fromstring(z.read(yol)).iter(NS + "row"):
            v = {}
            for c in row.iter(NS + "c"):
                inl, val = c.find(NS + "is"), c.find(NS + "v")
                t = "".join(x.text or "" for x in inl.iter(NS + "t")) if inl is not None else (val.text or "" if val is not None else "")
                if c.get("t") == "s" and t:
                    t = ss[int(t)]
                v[re.sub(r"\d", "", c.get("r") or "")] = t.strip()
            if cols is None:
                h = {}
                for col, t in v.items():
                    k = (anahtar or head_key)(t) if t else None
                    if k and k not in h:
                        h[k] = col
                if all(k in h for k in gerekli):
                    cols = h
                continue
            r = {k: v.get(c, "") for k, c in cols.items()}
            if anahtar:
                if "tarih" in gerekli:
                    r["tarih"] = to_date(r["tarih"])
                if all(r[k] for k in gerekli):
                    out.append(r)
                    n += 1
                continue
            son_tarih = to_date(r["tarih"]) or son_tarih
            if not r["yapilan"] or not son_tarih:
                continue
            r["tarih"] = son_tarih
            r["durum"] = parse_durum(r.get("durum"))
            r["sure"] = parse_sure(r.get("sure"))
            r["termin"] = to_date(r.get("termin"))
            out.append(r)
            n += 1
        if n:
            sayfalar.append({"ad": ad, "adet": n})
    return out, sayfalar


def parse_sure(v):
    v = norm(v)
    sa, dk = re.search(r"(\d+)\s*sa", v), re.search(r"(\d+)\s*dk", v)
    if sa or dk:
        return (int(sa[1]) * 60 if sa else 0) + (int(dk[1]) if dk else 0)
    return int(v) if v.isdigit() else 0


# ------------------------------------------------------------------ Excel yazma
BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def xe(s):
    return escape(BAD.sub("", str(s)), {'"': "&quot;"})


# Biçim numaraları styles.xml içindeki cellXfs sırasıdır
S_TITLE, S_SUB, S_HEAD, S_TEXT, S_DATE, S_OK, S_GO, S_WAIT, S_BIG, S_LBL, S_SEC, S_NUM = range(1, 13)
DURUM_STYLE = dict(zip(DURUMLAR, (S_OK, S_GO, S_WAIT)))

STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="1"><numFmt numFmtId="164" formatCode="dd\\.mm\\.yyyy"/></numFmts>
<fonts count="8"><font><sz val="10"/><name val="Segoe UI"/></font>
<font><b/><sz val="16"/><color rgb="FF1E3A6E"/><name val="Segoe UI"/></font>
<font><sz val="10"/><color rgb="FF5A6780"/><name val="Segoe UI"/></font>
<font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Segoe UI"/></font>
<font><b/><sz val="10"/><color rgb="FF17633A"/><name val="Segoe UI"/></font>
<font><b/><sz val="10"/><color rgb="FF8A5A00"/><name val="Segoe UI"/></font>
<font><b/><sz val="10"/><color rgb="FFA02C1C"/><name val="Segoe UI"/></font>
<font><b/><sz val="12"/><color rgb="FF1E3A6E"/><name val="Segoe UI"/></font></fonts>
<fills count="6"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF2855B8"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFDFF3E6"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFDF0CF"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFBE3DE"/></patternFill></fill></fills>
<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>
<border><left style="thin"><color rgb="FFD3DAE6"/></left><right style="thin"><color rgb="FFD3DAE6"/></right><top style="thin"><color rgb="FFD3DAE6"/></top><bottom style="thin"><color rgb="FFD3DAE6"/></bottom><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="13"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="3" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left" vertical="top"/></xf>
<xf numFmtId="0" fontId="4" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="5" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="6" fillId="5" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="1" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment horizontal="left"/></xf>
<xf numFmtId="0" fontId="2" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1"/>
<xf numFmtId="0" fontId="7" fillId="0" borderId="0" xfId="0" applyFont="1"/>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment horizontal="right" vertical="top"/></xf></cellXfs>
</styleSheet>"""


class Sheet:
    def __init__(self, ad, widths, freeze=0):
        self.ad, self.widths, self.freeze, self.rows, self.filter, self.merges, self.drawing = ad, widths, freeze, [], "", [], False

    def add(self, *cells, height=None):
        self.rows.append((cells, height))
        return len(self.rows)

    def xml(self):
        o = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/'
             'spreadsheetml/2006/main"><sheetPr><pageSetUpPr fitToPage="1"/></sheetPr><sheetViews><sheetView showGridLines="0" workbookViewId="0">']
        if self.freeze:
            o.append(f'<pane ySplit="{self.freeze}" topLeftCell="A{self.freeze + 1}" activePane="bottomLeft" state="frozen"/>')
        o.append("</sheetView></sheetViews><cols>")
        o += [f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(self.widths, 1)]
        o.append("</cols><sheetData>")
        for n, (cells, h) in enumerate(self.rows, 1):
            o.append(f'<row r="{n}"' + (f' ht="{h}" customHeight="1"' if h else "") + ">")
            for i, c in enumerate(cells):
                if c is None:
                    continue
                v, st = c
                ref = f"{chr(65 + i)}{n}"
                if isinstance(v, (int, float)):
                    o.append(f'<c r="{ref}" s="{st}"><v>{v}</v></c>')
                elif v == "":
                    o.append(f'<c r="{ref}" s="{st}"/>')
                else:
                    o.append(f'<c r="{ref}" s="{st}" t="inlineStr"><is><t xml:space="preserve">{xe(v)}</t></is></c>')
            o.append("</row>")
        o.append("</sheetData>")
        if self.filter:
            o.append(f'<autoFilter ref="{self.filter}"/>')
        if self.merges:
            o.append(f'<mergeCells count="{len(self.merges)}">' + "".join(f'<mergeCell ref="{m}"/>' for m in self.merges) + "</mergeCells>")
        o.append('<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.3" footer="0.3"/>'
                 '<pageSetup paperSize="9" orientation="landscape" fitToWidth="1" fitToHeight="0"/>' + (f'<drawing xmlns:r="{OD}" r:id="rId1"/>' if self.drawing else "") + "</worksheet>")
        return "".join(o)


def serial(iso):
    return (date.fromisoformat(iso) - date(1899, 12, 30)).days


def who(rep):
    a = rep["ayar"]
    return "  ·  ".join(x for x in (a["ad"], a["departman"], a["firma"]) if x)


def make_xlsx(rep):
    termin = any(r["termin"] for r in rep["isler"] + rep["devreden"])
    sureli = "sure" not in rep["gizle"]
    L = Sheet("İşler", [12, 12, 17, 20, 62, 15, 22, 36, 11] + [12] * termin, freeze=4)
    if not sureli:
        del L.widths[8]
    logo = load_logo(240, 62)
    L.add((f"{rep['tur_adi']} — {rep['baslik']}", S_TITLE), height=28)
    L.add((who(rep), S_SUB))
    L.add()
    L.add(*[(h, S_HEAD) for h in ("Tarih", "Gün", "Birim", "Kişi", "Yapılan İş", "Durum", "ERP Ekran", "Not / Açıklama") + ("Süre",) * sureli + ("Termin",) * termin], height=22)

    def satir(r):
        notu = not_takip(r)
        # Hücre içi metin kaydırıldığında satır yüksekliği açılışta doğru olsun
        n = max(sum(max(1, -(-len(p) // w)) for p in t.split("\n")) for t, w in
                ((r["yapilan"], 58), (notu, 33), (r["ekran"], 19), (r["kisi"], 17), (r["birim"], 14)))
        L.add((serial(r["tarih"]), S_DATE), (r["gun"], S_TEXT), (r["birim"], S_TEXT), (r["kisi"], S_TEXT), (r["yapilan"], S_TEXT),
              (r["durum"], DURUM_STYLE[r["durum"]]), (r["ekran"], S_TEXT), (notu, S_TEXT),
              *([(fmt_sure(r["sure"]) if r["sure"] else "", S_NUM)] if sureli else []),
              *([(serial(r["termin"]) if r["termin"] else "", S_DATE)] if termin else []), height=min(400, 5 + 15 * n))
    for r in rep["isler"]:
        satir(r)
    if rep["isler"]:
        L.filter = f"A4:{chr(64 + len(L.widths))}{len(L.rows)}"
    if rep["devreden"]:
        L.add()
        L.add(("Önceki dönemden devam eden işler", S_SEC))
        for r in rep["devreden"]:
            satir(r)

    O = Sheet("Özet", [30, 14, 14, 4, 30, 14, 14])
    O.add((f"ÖZET — {rep['baslik']}", S_TITLE), height=28)
    O.add((who(rep), S_SUB))
    O.add()
    O.add(("Toplam iş", S_LBL), (rep["toplam"], S_BIG))
    for d in DURUMLAR:
        O.add((d, DURUM_STYLE[d]), (rep["sayilar"][d], S_BIG))
    if rep["onceki_donem"]:
        O.add(("Bir önceki dönemde toplam iş", S_LBL), (rep["onceki_donem"]["toplam"], S_BIG))
    if rep["devreden"]:
        O.add(("Önceki dönemden devam eden", S_LBL), (len(rep["devreden"]), S_BIG))
    if rep["sure"]:
        O.add(("Toplam süre", S_LBL), (fmt_sure(rep["sure"]), S_BIG))
    if rep["birimler"] or rep["kisiler"]:
        O.add()
        O.add(("Birim", S_HEAD), ("İş sayısı", S_HEAD), ("Süre", S_HEAD), None, ("Kişi", S_HEAD), ("İş sayısı", S_HEAD), ("Süre", S_HEAD))
    for i in range(max(len(rep["birimler"]), len(rep["kisiler"]))):
        c = []
        for liste in (rep["birimler"], rep["kisiler"]):
            if i < len(liste):
                x = liste[i]
                c += [(x["ad"], S_TEXT), (x["adet"], S_NUM), (fmt_sure(x["sure"]) if x["sure"] else "", S_NUM)]
            else:
                c += [None] * 3
            c.append(None)
        O.add(*c[:7])
    for t, k in (("Genel değerlendirme", "notu"), ("Sonraki dönem planı", "plan")):
        if rep[k]:
            O.add()
            O.add((t, S_SEC))
            n = O.add((rep[k], S_TEXT), height=min(400, 8 + 15 * sum(1 + len(p) // 105 for p in rep[k].split("\n"))))
            O.merges.append(f"A{n}:G{n}")
    sheets = [L, O]
    if rep.get("toplantilar"):
        M = Sheet("Toplantı ve Eğitim", [12, 9, 12, 46, 24, 20, 13, 34, 50], freeze=3)
        M.add((f"TOPLANTI VE EĞİTİMLER — {rep['baslik']}", S_TITLE), height=28)
        M.add()
        M.add(*[(h, S_HEAD) for h in ("Tarih", "Saat", "Tür", "Başlık", "Firma", "Modül / ürün", "Durum", "Katılımcılar", "Kararlar")], height=22)
        for t in rep["toplantilar"]:
            kat = ", ".join(k["ad"] for k in t["katilimcilar"] if k["katildi"])
            n = max(sum(max(1, -(-len(x) // w)) for x in m.split("\n")) for m, w in ((t["baslik"], 42), (kat, 31), (t["kararlar"], 46)))
            M.add((serial(t["tarih"]), S_DATE), (t["saat"], S_TEXT), ("Eğitim" if t["tur"] == "egitim" else "Toplantı", S_TEXT), (t["baslik"], S_TEXT), (t["firma"], S_TEXT),
                  (t["modul"], S_TEXT), (t["durum"], S_TEXT), (kat, S_TEXT), (t["kararlar"], S_TEXT), height=min(400, 5 + 15 * n))
        sheets.append(M)
    sira = range(1, len(sheets) + 1)
    buf = io.BytesIO()
    main = "application/vnd.openxmlformats-officedocument.spreadsheetml."
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   f'<Override PartName="/xl/workbook.xml" ContentType="{main}sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="{main}styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{main}worksheet+xml"/>' for i in sira)
                   + ('<Default Extension="png" ContentType="image/png"/><Default Extension="jpg" ContentType="image/jpeg"/>'
                      '<Override PartName="/xl/drawings/drawing1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>' if logo else "")
                   + "</Types>")
        if logo:
            L.drawing = True
            z.writestr("xl/worksheets/_rels/sheet1.xml.rels", RELS.format(f'<Relationship Id="rId1" Type="{OD}/drawing" Target="../drawings/drawing1.xml"/>'))
            z.writestr("xl/drawings/_rels/drawing1.xml.rels", RELS.format(f'<Relationship Id="rIdLogo" Type="{OD}/image" Target="../media/logo.{logo[0]}"/>'))
            z.writestr(f"xl/media/logo.{logo[0]}", logo[1])
            z.writestr("xl/drawings/drawing1.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
                       f'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="{OD}"><xdr:oneCellAnchor><xdr:from><xdr:col>7</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>0</xdr:row><xdr:rowOff>30000</xdr:rowOff></xdr:from>'
                       f'<xdr:ext cx="{logo[2]}" cy="{logo[3]}"/><xdr:pic>{picture(logo, "xdr")}</xdr:pic><xdr:clientData/></xdr:oneCellAnchor></xdr:wsDr>')
        z.writestr("_rels/.rels", RELS.format('<Relationship Id="rId1" Type="' + OD + '/officeDocument" Target="xl/workbook.xml"/>'))
        defs = f"<definedNames><definedName name=\"_xlnm._FilterDatabase\" localSheetId=\"0\" hidden=\"1\">'İşler'!$A$4:${L.filter[3]}${L.filter[4:]}</definedName></definedNames>" if L.filter else ""
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   f'xmlns:r="{OD}"><sheets>' + "".join(f'<sheet name="{s.ad}" sheetId="{i}" r:id="rId{i}"/>' for i, s in enumerate(sheets, 1))
                   + f"</sheets>{defs}</workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", RELS.format("".join(f'<Relationship Id="rId{i}" Type="{OD}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in sira)
                                                             + f'<Relationship Id="rIdStil" Type="{OD}/styles" Target="styles.xml"/>'))
        z.writestr("xl/styles.xml", STYLES)
        for i, s in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", s.xml())
    return buf.getvalue()


OD = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/'
        'package/2006/relationships">{}</Relationships>')


# ------------------------------------------------------------------ Word yazma
def make_docx(rep):
    def run(t, b=False, color=None, sz=None):
        pr = ("<w:b/>" if b else "") + (f'<w:color w:val="{color}"/>' if color else "") + (f'<w:sz w:val="{sz}"/>' if sz else "")
        ic = "<w:br/>".join(f'<w:t xml:space="preserve">{xe(p)}</w:t>' for p in str(t).split("\n"))
        return f"<w:r><w:rPr>{pr}</w:rPr>{ic}</w:r>"

    def p(*runs, style=None, after=80):
        st = f'<w:pStyle w:val="{style}"/>' if style else f'<w:spacing w:after="{after}"/>'
        return f"<w:p><w:pPr>{st}</w:pPr>{''.join(runs)}</w:p>"

    def table(widths, head, rows):
        o = ['<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:tblBorders>' % sum(widths)
             + "".join(f'<w:{k} w:val="single" w:sz="4" w:space="0" w:color="D3DAE6"/>' for k in ("top", "left", "bottom", "right", "insideH", "insideV"))
             + '</w:tblBorders><w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="50" w:type="dxa"/><w:left w:w="90" w:type="dxa"/><w:bottom w:w="50" w:type="dxa"/><w:right w:w="90" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>'
             + "".join(f'<w:gridCol w:w="{w}"/>' for w in widths) + "</w:tblGrid>"]

        def cell(w, runs, fill=None):
            shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ""
            return f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{shd}</w:tcPr>{p(*runs, after=0)}</w:tc>'
        o.append('<w:tr><w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>' + "".join(cell(w, [run(h, True, "FFFFFF")], "2855B8") for w, h in zip(widths, head)) + "</w:tr>")
        for r in rows:
            o.append("<w:tr><w:trPr><w:cantSplit/></w:trPr>" + "".join(cell(w, *c) for w, c in zip(widths, r)) + "</w:tr>")
        return "".join(o) + "</w:tbl>" + p(after=60)

    renk = dict(zip(DURUMLAR, (("17633A", "DFF3E6"), ("8A5A00", "FDF0CF"), ("A02C1C", "FBE3DE"))))

    def is_tablosu(liste):
        rows = []
        for r in liste:
            ic = [run(r["yapilan"])]
            alt = "  ·  ".join(x for x in (f"Ekran: {r['ekran']}" if r["ekran"] else "", f"Not: {r['aciklama']}" if r["aciklama"] else "",
                                           f"Süre: {fmt_sure(r['sure'])}" if r["sure"] else "",
                                           f"Termin: {tr_date(r['termin'])}" if r["termin"] and r["durum"] != DURUMLAR[0] else "") if x)
            for t in r["takip"]:
                alt += ("\n" if alt else "") + f"{date.fromisoformat(t['tarih']):%d.%m.%Y}: {t['metin']}"
            if alt:
                ic.append("<w:r><w:br/></w:r>" + run(alt, color="5A6780", sz=17))
            d = date.fromisoformat(r["tarih"])
            rows.append([([run(f"{d:%d.%m.%Y}\n{r['gun']}")],), ([run("\n".join(x for x in (r["birim"], r["kisi"]) if x))],), (ic,),
                         ([run(r["durum"], True, renk[r["durum"]][0])], renk[r["durum"]][1])])
        return table([1400, 2100, 4700, 1500], ["Tarih", "Birim / Kişi", "Yapılan İş", "Durum"], rows)

    logo, g, resimler = load_logo(220, 70), [], rep.get("resimler") or []
    if logo:
        g.append(p(inline_image(logo, "rIdLogo", 1, "Firma logosu"), after=160))
    g += [p(run(rep["tur_adi"]), style="Title"), p(run(rep["baslik"], True, sz=24))]
    if who(rep):
        g.append(p(run(who(rep), color="5A6780"), after=160))
    if "govde" in rep:
        g += rep["govde"](run, p, table, is_tablosu)
    else:
        s = rep["sayilar"]
        kutular = [("Toplam", rep["toplam"]), *s.items()] + ([("Süre", fmt_sure(rep["sure"]))] if rep["sure"] else [])
        w = 9700 // len(kutular)
        g.append(table([w] * len(kutular), [k for k, _ in kutular], [[([run(v, True, "1E3A6E", 32)],) for _, v in kutular]]))
        if rep["notu"]:
            g += [p(run("Genel değerlendirme"), style="Heading1"), p(run(rep["notu"]))]
        g.append(p(run("Yapılan işler"), style="Heading1"))
        g.append(is_tablosu(rep["isler"]) if rep["isler"] else p(run("Bu dönemde kayıt yok.")))
        if rep["devreden"]:
            g += [p(run("Önceki dönemden devam eden işler"), style="Heading1"), is_tablosu(rep["devreden"])]
        if rep.get("toplantilar"):
            g += [p(run("Toplantı ve eğitimler"), style="Heading1"), table([1400, 1300, 4600, 2400], ["Tarih", "Tür", "Konu", "Firma / katılım"], [
                [([run(f"{date.fromisoformat(t['tarih']):%d.%m.%Y}" + (f"\n{t['saat']}" if t["saat"] else ""))],), ([run("Eğitim" if t["tur"] == "egitim" else "Toplantı")],),
                 ([run(t["baslik"])] + ([run("\n" + t["kararlar"], color="5A6780", sz=17)] if t["kararlar"] else []),),
                 ([run("\n".join(x for x in (t["firma"], f"{sum(k['katildi'] for k in t['katilimcilar'])} kişi" if t["katilimcilar"] else "") if x))],)]
                for t in rep["toplantilar"]])]
        if rep["plan"]:
            g += [p(run("Sonraki dönem planı"), style="Heading1"), p(run(rep["plan"]))]
    wns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    doc = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{wns}"><w:body>{"".join(g)}'
           '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1100" w:bottom="1000" w:left="1100" w:header="600" w:footer="600" w:gutter="0"/></w:sectPr></w:body></w:document>')

    def stil(i, ad, sz, before):
        return (f'<w:style w:type="paragraph" w:styleId="{i}"><w:name w:val="{ad}"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
                f'<w:pPr><w:keepNext/><w:spacing w:before="{before}" w:after="80"/></w:pPr><w:rPr><w:b/><w:color w:val="1E3A6E"/><w:sz w:val="{sz}"/></w:rPr></w:style>')
    styles = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="{wns}"><w:docDefaults><w:rPrDefault><w:rPr>'
              '<w:rFonts w:ascii="Segoe UI" w:hAnsi="Segoe UI" w:cs="Segoe UI" w:eastAsia="Segoe UI"/><w:sz w:val="19"/><w:lang w:val="tr-TR"/></w:rPr></w:rPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
              + stil("Title", "Title", 36, 0) + stil("Heading1", "heading 1", 25, 200) + "</w:styles>")
    wm = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   f'<Override PartName="/word/document.xml" ContentType="{wm}document.main+xml"/><Override PartName="/word/styles.xml" ContentType="{wm}styles+xml"/>'
                   + ('<Default Extension="png" ContentType="image/png"/><Default Extension="jpg" ContentType="image/jpeg"/>' if logo or resimler else "") + "</Types>")
        if logo:
            z.writestr(f"word/media/logo.{logo[0]}", logo[1])
        for n, x in enumerate(resimler, 1):
            z.writestr(f"word/media/r{n}.{x[0]}", x[1])
        z.writestr("_rels/.rels", RELS.format(f'<Relationship Id="rId1" Type="{OD}/officeDocument" Target="word/document.xml"/>'))
        z.writestr("word/_rels/document.xml.rels", RELS.format(f'<Relationship Id="rId1" Type="{OD}/styles" Target="styles.xml"/>'
                                                              + (f'<Relationship Id="rIdLogo" Type="{OD}/image" Target="media/logo.{logo[0]}"/>' if logo else "")
                                                              + "".join(f'<Relationship Id="rIdR{n}" Type="{OD}/image" Target="media/r{n}.{x[0]}"/>' for n, x in enumerate(resimler, 1))))
        z.writestr("word/document.xml", doc)
        z.writestr("word/styles.xml", styles)
    return buf.getvalue()


def export(rep, tur):
    os.makedirs(REPORT_DIR, exist_ok=True)
    data = make_xlsx(rep) if tur == "xlsx" else make_docx(rep)
    ad = {"HAFTALIK": "Haftalık Rapor", "AYLIK": "Aylık Rapor", "İŞ": "İş Listesi"}.get(rep["tur_adi"].split()[0], "Çalışma Raporu")
    kok = f"{ad} {rep['baslik']}" if ad == "Aylık Rapor" else f"{ad} {rep['bas']} - {rep['son']}"
    if ad != "Aylık Rapor" and " · " in rep["baslik"]:  # süzülmüş rapor: birim / kişi adı dosya adında da görünsün
        kok += " " + " ".join(rep["baslik"].split(" · ")[1:])
    return write_report(kok, tur, data)


def write_report(kok, tur, data):
    os.makedirs(REPORT_DIR, exist_ok=True)
    kok = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", kok.replace(" · ", " "))[:120].strip(". ")
    for i in range(1, 100):  # önceki rapor Excel'de açıksa ya da duruyorsa üzerine yazma
        yol = os.path.join(REPORT_DIR, kok + (f" ({i})" if i > 1 else "") + "." + tur)
        try:
            with open(yol, "xb") as f:
                f.write(data)
            return yol
        except FileExistsError:
            continue
    raise ValueError("Raporlar klasöründe aynı adlı çok fazla dosya var.")


# ------------------------------------------------------------------ sunucu
class Life:
    """Pencere kapanınca uygulama da kapansın. Saat yerine sayaç kullanılır: uyku modundan dönüşte kapanmaz."""
    kalan = 90

    bitir = False  # güncelleme istendi: açık pencerenin yoklaması kapanmayı geciktirmesin

    @classmethod
    def ping(cls):
        cls.kalan = 200  # arka plandaki pencereler dakikada bir yoklama gönderebilir

    @classmethod
    def closing(cls):
        cls.kalan = min(cls.kalan, 6)  # sayfa yenilenmişse yeni yoklama bunu iptal eder

    @classmethod
    def wait(cls):
        while cls.kalan > 0 and not cls.bitir:
            time.sleep(1)
            cls.kalan -= 1


class Handler(BaseHTTPRequestHandler):
    store = None

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def handle_any(self, post):
        u = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if (self.headers.get("Host") or "").split(":")[0] not in ("127.0.0.1", "localhost"):
            return self.send(403, {"hata": "yasak"})
        if u.path == "/ikon.ico" and not post:
            with open(os.path.join(HERE, "islerim.ico"), "rb") as f:
                return self.send(200, f.read(), "image/x-icon")
        if not secrets.compare_digest(q.get("t", "").encode(), TOKEN.encode()):
            return self.send(403, {"hata": "Uygulamayı kısayolundan yeniden açın."})
        body = b""
        if post:
            n = int(self.headers.get("Content-Length") or 0)
            if n > 40_000_000:
                return self.send(413, {"hata": "Dosya çok büyük."})
            body = self.rfile.read(n)
        try:
            return self.route(u.path, q, body, post)
        except ValueError as e:
            return self.send(400, {"hata": str(e)})
        except Exception:
            traceback.print_exc()
            return self.send(500, {"hata": "Beklenmeyen bir hata oldu. Ayrıntı hata.log dosyasında."})

    def route(self, path, q, body, post):
        st = self.store
        if not post:
            if path == "/":
                with open(os.path.join(HERE, "arayuz.html"), "rb") as f, open(os.path.join(HERE, "moduller.js"), "rb") as j:
                    return self.send(200, f.read().replace(b"/*MODULLER*/", j.read()), "text/html; charset=utf-8")
            if path == "/api/veri":
                return self.send(200, {"isler": st.all(), **st.modules(), "takip": st.follow(), "ekler": st.files(), "logo": int(os.path.getmtime(logo_path())) if logo_path() else 0, **st.routines(), "ayar": st.settings(), "klasor": DATA_DIR, "surum": VERSION})
            if path == "/api/rapor":
                return self.send(200, build_report(st, q))
            if path in ("/api/logo", "/api/ek"):
                yol = logo_path() if path == "/api/logo" else st.file_path(q.get("id") or 0)
                tur = RESIM.get(os.path.splitext(yol or "")[1].lower())
                if not tur or not os.path.isfile(yol):
                    return self.send(404, {"hata": "Resim bulunamadı."})
                with open(yol, "rb") as f:
                    return self.send(200, f.read(), tur)
            if path == "/api/yedekler":
                return self.send(200, st.backups())
            if path == "/api/ping":
                return self.send(200, {"ok": 1})
            return self.send(404, {"hata": "bulunamadı"})
        if path == "/api/canli":
            Life.ping()
            return self.send(200, {"yeni": bool(new_version()), "gelen": st.inbox()})
        if path == "/api/guncelle":
            start_update()
            self.send(200, {"ok": 1})
            Life.bitir = True
            return None
        if path == "/api/kapaniyor":
            Life.closing()
            return self.send(200, {})
        if path == "/api/ice-aktar":
            rows, sayfalar = read_xlsx(body)
            if not rows:
                raise ValueError("Bu dosyada \"Tarih\" ve \"Yapılan İş\" sütunları olan dolu bir sayfa bulunamadı.")
            return self.send(200, {**st.import_rows(rows), "sayfalar": sayfalar})
        if path == "/api/ek":
            st.add_file(q.get("is_id") or 0, q.get("ad") or "dosya", body, q.get("tur") or "is")
            return self.send(200, {"ok": 1})
        if path == "/api/logo":
            save_logo(body)
            return self.send(200, {"ok": 1})
        if path == "/api/kayit-aktar":
            return self.send(200, moduller.post(st, path, q, body, None))
        d = json.loads(body or b"{}")
        c = moduller.post(st, path, q, body, d)
        if c is not None:
            return self.send(200, c)
        if path == "/api/kaydet":
            return self.send(200, {"id": st.save(d)})
        if path == "/api/sil":
            st.delete(d["id"])
        elif path == "/api/geri-al":
            st.put_back(d["isler"])
        elif path == "/api/toplu":
            st.bulk(d["ids"], d["islem"], d.get("deger"), d.get("bitis") or "")
        elif path == "/api/ad-degistir":
            return self.send(200, {"adet": st.rename(d["alan"], d["eski"], d["yeni"])})
        elif path == "/api/takip":
            st.add_follow(d["is_id"], d["metin"])
        elif path == "/api/ek-ac":
            yol = st.file_path(d["id"])
            if not os.path.isfile(yol):
                raise ValueError("Dosya Ekler klasöründe bulunamadı.")
            if not os.environ.get("ISLERIM_TEST"):
                os.startfile(yol)
        elif path == "/api/ek-sil":
            st.delete_file(d["id"])
        elif path == "/api/takip-sil":
            st.delete_follow(d["id"])
        elif path == "/api/yedekle":
            st.copy_to(f"elle_{datetime.now():%Y-%m-%d_%H%M%S}.db")
        elif path == "/api/geri-yukle":
            st.restore(str(d["ad"]))
        elif path == "/api/liste-aktar":
            yol = export(build_list(st, d["ids"]), "xlsx")
            if not os.environ.get("ISLERIM_TEST"):
                os.startfile(yol)
            return self.send(200, {"dosya": os.path.basename(yol)})
        elif path == "/api/rutin":
            st.save_routine(d)
        elif path == "/api/rutin-sil":
            st.delete_routine(d["id"])
        elif path == "/api/rutin-atla":
            st.skip_routine(d["id"], d["tarih"], d.get("geri"))
        elif path == "/api/ayar":
            st.save_settings(d)
        elif path == "/api/rapor-notu":
            st.save_note(str(d["donem"]), str(d.get("notu") or ""), str(d.get("plan") or ""))
        elif path == "/api/disa-aktar":
            yol = export(build_report(st, d), "docx" if d.get("bicim") == "docx" else "xlsx")
            if not os.environ.get("ISLERIM_TEST"):
                os.startfile(yol)
            return self.send(200, {"dosya": os.path.basename(yol)})
        elif path == "/api/klasor":
            os.makedirs(REPORT_DIR, exist_ok=True)
            os.startfile(REPORT_DIR if d.get("ne") == "rapor" else DATA_DIR)
        else:
            return self.send(404, {"hata": "bulunamadı"})
        return self.send(200, {"ok": 1})

    def do_GET(self):
        self.handle_any(False)

    def do_POST(self):
        self.handle_any(True)


def new_version():
    """Kurulum betiği, uygulama açıkken yeni sürümü yanına Islerim.yeni.exe adıyla bırakır."""
    if getattr(sys, "frozen", False):
        y = os.path.join(os.path.dirname(sys.executable), "Islerim.yeni.exe")
        return y if os.path.isfile(y) else None
    return None


def start_update():
    """Bu uygulama kapanınca yeni sürümü yerine koyup açan küçük bir yardımcı başlatır."""
    y = new_version()
    if not y:
        raise ValueError("Yeni sürüm bulunamadı.")
    q = lambda s: "'" + s.replace("'", "''") + "'"
    ps = (f"Wait-Process -Id {os.getpid()},{os.getppid()} -Timeout 40 -ErrorAction SilentlyContinue; "
          f"for($i=0;$i -lt 40;$i++){{ try {{ Move-Item -LiteralPath {q(y)} -Destination {q(sys.executable)} -Force -ErrorAction Stop; break }} catch {{ Start-Sleep -Milliseconds 500 }} }}; "
          f"Start-Process -FilePath {q(sys.executable)}")
    subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps], cwd=DATA_DIR,
                     creationflags=0x08000000, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})


def find_browser():
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            if base and os.path.isfile(os.path.join(base, rel)):
                return os.path.join(base, rel)
    return None


def open_window(url):
    br = find_browser()
    if not br:
        import webbrowser
        webbrowser.open(url)
        return
    profil = os.path.join(os.environ.get("LOCALAPPDATA") or DATA_DIR, "Islerim", "pencere")
    subprocess.Popen([br, f"--app={url}", f"--user-data-dir={profil}", "--no-first-run", "--no-default-browser-check",
                      "--disable-sync", "--disable-features=Translate,msEdgeSidebarV2", "--window-size=1240,860", "--lang=tr"])


def running_url():
    try:
        with open(PORT_FILE, encoding="utf-8") as f:
            url = json.load(f)["url"]
        urllib.request.urlopen(url.replace("/?t=", "/api/ping?t="), timeout=2).read()
        return url
    except Exception:
        return None


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    if sys.stderr is None or getattr(sys, "frozen", False):
        sys.stderr = sys.stdout = open(os.path.join(DATA_DIR, "hata.log"), "a", encoding="utf-8", buffering=1)
    url = running_url()
    if url:
        return open_window(url)
    Handler.store = Store()
    ThreadingHTTPServer.allow_reuse_address = False
    ThreadingHTTPServer.daemon_threads = True
    for port in (47461, 47462, 47463, 0):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={TOKEN}"
    with open(PORT_FILE, "w", encoding="utf-8") as f:
        json.dump({"url": url}, f)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    if "--penceresiz" in sys.argv:
        Life.kalan = 10 ** 6
    else:
        open_window(url)
    try:
        Life.wait()
    finally:
        try:
            os.remove(PORT_FILE)
        except OSError:
            pass


moduller.A = SimpleNamespace(**globals())

if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        traceback.print_exc()
        ctypes.windll.user32.MessageBoxW(None, f"İşlerim açılamadı:\n\n{e}", APP_NAME, 0x10)
