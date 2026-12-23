# -*- coding: utf-8 -*-
"""İşlerim'in toplantı/eğitim, bilgi bankası ve rehber bölümleri.

A, ana uygulamanın (islerim.pyw) adlarını taşır; ana dosya yüklenirken doldurulur.
"""
import json
import os
import re
import sqlite3
from datetime import date

A = None

ALANLAR = {
    "toplanti": {"tur": "toplanti", "baslik": "", "tarih": "", "saat": "", "sure": 0, "yer": "", "firma": "", "modul": "",
                 "yoneten": "", "link": "", "durum": "Planlandı", "gundem": "", "notlar": "", "kararlar": ""},
    "bilgi": {"tur": "cozum", "baslik": "", "modul": "", "etiket": "", "sorun": "", "icerik": "", "yildiz": 0, "kullanim": 0, "son": ""},
    "rehber": {"ad": "", "firma": "", "birim": "", "unvan": "", "telefon": "", "eposta": "", "notlar": ""},
}
SECENEK = {("toplanti", "tur"): ("toplanti", "egitim"), ("toplanti", "durum"): ("Planlandı", "Yapıldı", "İptal"),
           ("bilgi", "tur"): ("cozum", "sql", "not")}
BASLIK = {"toplanti": "baslik", "bilgi": "baslik", "rehber": "ad"}
EK_TABLO = {"is": "isler", "toplanti": "toplanti", "bilgi": "bilgi"}
ESLENEN = ("isler", "rutinler", "toplanti", "bilgi", "rehber")


class Moduller:
    """Store sınıfına eklenen işlevler."""

    def migrate_modules(self):
        """Ana migrate() içinden, aynı işlem (transaction) altında çağrılır."""
        x = self.db.execute
        for t, alan in ALANLAR.items():
            x(f"CREATE TABLE IF NOT EXISTS {t}(id INTEGER PRIMARY KEY AUTOINCREMENT, "
              + ", ".join(f"{k} {'INTEGER DEFAULT 0' if isinstance(v, int) else 'TEXT DEFAULT ' + chr(39) * 2}" for k, v in alan.items()) + ")")
        x("CREATE TABLE IF NOT EXISTS katilimci(toplanti INTEGER, sira INTEGER, ad TEXT, katildi INTEGER DEFAULT 1)")
        x("CREATE TABLE IF NOT EXISTS aksiyon(id INTEGER PRIMARY KEY AUTOINCREMENT, toplanti INTEGER, metin TEXT, kisi TEXT DEFAULT '', termin TEXT DEFAULT '', is_id INTEGER DEFAULT 0)")
        for t in ("katilimci", "aksiyon"):
            x(f"DELETE FROM {t} WHERE toplanti NOT IN (SELECT id FROM toplanti)")
        if "tur" not in self.columns("ek"):
            x("ALTER TABLE ek ADD COLUMN tur TEXT DEFAULT 'is'")
        for tur, t in EK_TABLO.items():
            x(f"DELETE FROM ek WHERE tur=? AND is_id NOT IN (SELECT id FROM {t})", (tur,))
        # Ekip kullanımına hazırlık: her kaydın değişmeyen kimliği, son değişiklik anı, ekleyeni ve silinenlerin izi
        x("CREATE TABLE IF NOT EXISTS silinen(uid TEXT PRIMARY KEY, tablo TEXT, zaman TEXT)")
        simdi = "strftime('%Y-%m-%dT%H:%M:%fZ','now')"
        for t in ESLENEN:
            var = self.columns(t)
            for k in ("uid", "guncelleme", "ekleyen"):
                if k not in var:
                    x(f"ALTER TABLE {t} ADD COLUMN {k} TEXT DEFAULT ''")
            x(f"UPDATE {t} SET uid=lower(hex(randomblob(16))) WHERE uid=''")
            x(f"""CREATE TRIGGER IF NOT EXISTS {t}_ekle AFTER INSERT ON {t} BEGIN
                UPDATE {t} SET uid=CASE WHEN NEW.uid='' THEN lower(hex(randomblob(16))) ELSE NEW.uid END, guncelleme={simdi},
                    ekleyen=CASE WHEN NEW.ekleyen='' THEN coalesce((SELECT deger FROM ayar WHERE ad='ad'),'') ELSE NEW.ekleyen END WHERE id=NEW.id;
                DELETE FROM silinen WHERE uid=NEW.uid; END""")
            x(f"""CREATE TRIGGER IF NOT EXISTS {t}_degis AFTER UPDATE ON {t} WHEN NEW.guncelleme=OLD.guncelleme BEGIN
                UPDATE {t} SET guncelleme={simdi} WHERE id=NEW.id; END""")
            x(f"""CREATE TRIGGER IF NOT EXISTS {t}_sil AFTER DELETE ON {t} BEGIN
                INSERT OR REPLACE INTO silinen VALUES(OLD.uid,'{t}',{simdi}); END""")

    def columns(self, t):
        return {r[1] for r in self.db.execute(f"PRAGMA table_info({t})")}

    def modules(self):
        """Arayüzün kullandığı bütün bölüm kayıtları."""
        with self.lock:
            x = lambda s: [dict(r) for r in self.db.execute(s)]
            top = x("SELECT * FROM toplanti ORDER BY tarih DESC, saat DESC, id DESC")
            kat, aks = {}, {}
            for r in x("SELECT * FROM katilimci ORDER BY sira"):
                kat.setdefault(r["toplanti"], []).append({"ad": r["ad"], "katildi": r["katildi"]})
            for r in x("SELECT * FROM aksiyon ORDER BY id"):
                aks.setdefault(r["toplanti"], []).append(r)
            for t in top:
                t["katilimcilar"], t["aksiyonlar"] = kat.get(t["id"], []), aks.get(t["id"], [])
            return {"toplanti": top, "bilgi": x("SELECT * FROM bilgi ORDER BY yildiz DESC, baslik"), "rehber": x("SELECT * FROM rehber ORDER BY ad")}

    def clean_record(self, t, d):
        r = {}
        for k, v in ALANLAR[t].items():
            if isinstance(v, int):
                try:
                    r[k] = max(0, int(float(d.get(k) or 0)))
                except (TypeError, ValueError):
                    raise ValueError("Sayı alanlarından biri geçerli değil.")
            else:
                r[k] = str(d.get(k) if d.get(k) is not None else v).strip()
            sec = SECENEK.get((t, k))
            if sec and r[k] not in sec:
                r[k] = sec[0]
        if not r[BASLIK[t]]:
            raise ValueError("Ad soyad boş olamaz." if t == "rehber" else "Başlık boş olamaz.")
        if t == "toplanti":
            try:
                r["tarih"] = date.fromisoformat(r["tarih"]).isoformat()
            except ValueError:
                raise ValueError("Tarih geçerli değil.")
            if r["saat"] and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", r["saat"]):
                raise ValueError("Saat geçerli değil.")
        return r

    def save_record(self, t, d):
        r = self.clean_record(t, d)
        kat, aks = [], []
        if t == "toplanti":
            gorulen = set()
            for k in d.get("katilimcilar") or []:
                ad = str(k.get("ad") or "").strip()
                if ad and A.norm(ad) not in gorulen:
                    gorulen.add(A.norm(ad))
                    kat.append((ad, 1 if k.get("katildi") else 0))
            for a in d.get("aksiyonlar") or []:
                metin = str(a.get("metin") or "").strip()
                if not metin:
                    continue
                termin = str(a.get("termin") or "")
                try:
                    termin = date.fromisoformat(termin).isoformat() if termin else ""
                except ValueError:
                    raise ValueError("Aksiyon termini geçerli değil.")
                aks.append({"metin": metin, "kisi": str(a.get("kisi") or "").strip(), "termin": termin, "is_id": int(a.get("is_id") or 0)})
        with self.lock:
            with self.db:
                if d.get("id"):
                    i = int(d["id"])
                    if not self.db.execute(f"UPDATE {t} SET {','.join(k + '=:' + k for k in r)} WHERE id=:id", {**r, "id": i}).rowcount:
                        raise ValueError("Bu kayıt bulunamadı.")
                else:
                    i = self.db.execute(f"INSERT INTO {t}({','.join(r)}) VALUES({','.join(':' + k for k in r)})", r).lastrowid
            if t == "toplanti":
                self.save_meeting_parts(i, r, kat, aks)
        return i

    def save_meeting_parts(self, i, r, kat, aks):
        """Katılımcıları yazar; her aksiyonu bir işe bağlar (yoksa işi oluşturur)."""
        isler = {x["id"]: x for x in self.all()}
        for a in aks:
            e = isler.get(a["is_id"])
            if e:
                if (e["yapilan"], e["kisi"], e["termin"]) != (a["metin"], a["kisi"], a["termin"]):
                    self.save({**e, "yapilan": a["metin"], "kisi": a["kisi"], "termin": a["termin"]})
            elif not a["is_id"]:
                kisi = next((x for x in self.db.execute("SELECT * FROM rehber") if A.norm(x["ad"]) == A.norm(a["kisi"])), None)
                a["is_id"] = self.save({"tarih": min(r["tarih"], date.today().isoformat()), "yapilan": a["metin"], "kisi": a["kisi"],
                                        "birim": kisi["birim"] if kisi else "", "ekran": r["modul"], "durum": A.DURUMLAR[1], "termin": a["termin"],
                                        "aciklama": ("Eğitim: " if r["tur"] == "egitim" else "Toplantı: ") + r["baslik"]})
        with self.db:
            self.db.execute("DELETE FROM katilimci WHERE toplanti=?", (i,))
            self.db.executemany("INSERT INTO katilimci VALUES(?,?,?,?)", [(i, n, ad, k) for n, (ad, k) in enumerate(kat)])
            self.db.execute("DELETE FROM aksiyon WHERE toplanti=?", (i,))
            self.db.executemany("INSERT INTO aksiyon(toplanti,metin,kisi,termin,is_id) VALUES(?,?,?,?,?)",
                                [(i, a["metin"], a["kisi"], a["termin"], a["is_id"]) for a in aks])

    def delete_record(self, t, i):
        # Katılımcı, aksiyon ve ek satırları "Geri al" için kalır; sonraki açılışta temizlenir
        with self.lock, self.db:
            self.db.execute(f"DELETE FROM {t} WHERE id=?", (int(i),))

    def undelete_record(self, t, d):
        r = self.clean_record(t, d)
        r.update(id=int(d["id"]), uid=str(d.get("uid") or ""), ekleyen=str(d.get("ekleyen") or ""))
        with self.lock, self.db:
            self.db.execute(f"INSERT OR REPLACE INTO {t}({','.join(r)}) VALUES({','.join(':' + k for k in r)})", r)

    def used(self, i):
        with self.lock, self.db:
            self.db.execute("UPDATE bilgi SET kullanim=kullanim+1, son=? WHERE id=?", (date.today().isoformat(), int(i)))

    def people_from_tasks(self):
        """İşlerde ve toplantılarda geçen, rehberde olmayan kişileri ekler."""
        with self.lock:
            var = {A.norm(r["ad"]) for r in self.db.execute("SELECT ad FROM rehber")}
            yeni = {}
            for r in self.all():
                n = A.norm(r["kisi"])
                if n and n not in var:
                    e = yeni.setdefault(n, {"ad": r["kisi"], "b": {}})
                    if r["kisi"][0].isupper() and not e["ad"][0].isupper():
                        e["ad"] = r["kisi"]
                    if r["birim"]:
                        e["b"][r["birim"]] = e["b"].get(r["birim"], 0) + 1
            for r in self.db.execute("SELECT ad FROM katilimci").fetchall():
                n = A.norm(r["ad"])
                if n and n not in var:
                    yeni.setdefault(n, {"ad": r["ad"], "b": {}})
            for e in yeni.values():
                self.save_record("rehber", {"ad": e["ad"], "birim": max(e["b"], key=e["b"].get) if e["b"] else ""})
        return len(yeni)

    def import_records(self, t, rows):
        yeni = atlanan = 0
        with self.lock:
            an = (lambda r: (A.norm(r["baslik"]), r["tarih"])) if t == "toplanti" else (lambda r: A.norm(r["ad"]))
            var = {an(r) for r in self.db.execute(f"SELECT * FROM {t}")}
            for r in rows:
                if an(r) in var:
                    atlanan += 1
                    continue
                var.add(an(r))
                self.save_record(t, r)
                yeni += 1
        return {"yeni": yeni, "atlanan": atlanan}

    def inbox(self):
        """Notlarım'ın Gelen klasörüne bıraktığı kayıtları alır; alınan kayıt sayısını döndürür."""
        d, n = os.path.join(A.DATA_DIR, "Gelen"), 0
        if not os.path.isdir(d):
            return 0
        with self.lock:
            for f in sorted(x for x in os.listdir(d) if x.endswith(".json")):
                yol = os.path.join(d, f)
                try:
                    with open(yol, encoding="utf-8") as h:
                        g = json.load(h)
                    if g["ne"] == "is":
                        n += self.import_rows([self.clean(k) for k in g["kayitlar"]])["yeni"]
                    elif g["ne"] == "bilgi":
                        var = {(A.norm(r["baslik"]), r["icerik"]) for r in self.db.execute("SELECT baslik,icerik FROM bilgi")}
                        for k in g["kayitlar"]:
                            k = self.clean_record("bilgi", k)
                            if (A.norm(k["baslik"]), k["icerik"]) not in var:
                                self.save_record("bilgi", k)
                                n += 1
                    else:
                        raise ValueError("bilinmeyen tür")
                    os.remove(yol)
                except (ValueError, KeyError, TypeError, AttributeError):
                    os.replace(yol, yol + ".hata")  # bozuk dosya her seferinde yeniden denenmesin
                except OSError:
                    continue  # dosya o an başka programda; sonraki yoklamada alınır
        return n

    def meetings_in(self, bi, si):
        return sorted((t for t in self.modules()["toplanti"] if bi <= t["tarih"] <= si and t["durum"] != "İptal"), key=lambda t: (t["tarih"], t["saat"]))


# ------------------------------------------------------------------ Excel başlıkları
def training_key(h):
    h = A.norm(h).replace("_", " ")
    for k, pat in (("link", r"link|youtube|video"), ("baslik", r"egitimin adi|^egitim( adi| konusu)?$|^konu$|^baslik$"), ("modul", r"urun|modul"),
                   ("tarih", r"^tarih"), ("firma", r"^firma|^musteri"), ("yoneten", r"^egitmen|^egitimi veren")):
        if re.search(pat, h):
            return k
    return None


def contact_key(h):
    h = A.norm(h).replace("_", " ")
    for k, pat in (("eposta", r"mail|e-?posta"), ("ad", r"^(ad|isim|kisi|personel)( |$|i$)|^adi soyadi"), ("firma", r"^firma|^sirket|^musteri"),
                   ("birim", r"^birim|^departman|^bolum"), ("unvan", r"^unvan|^gorev"), ("telefon", r"tel|gsm|cep"), ("notlar", r"^not|^aciklama")):
        if re.search(pat, h):
            return k
    return None


def import_excel(st, t, data):
    if t == "toplanti":
        rows, _ = A.read_xlsx(data, training_key, ("tarih", "baslik"))
        for r in rows:
            r.update(tur="egitim", durum="Yapıldı" if r["tarih"] <= date.today().isoformat() else "Planlandı",
                     link=(r.get("link") or "").replace("﻿", "").strip())
        hata = "Eğitim adı ve tarih sütunları olan dolu bir sayfa bulunamadı."
    else:
        rows, _ = A.read_xlsx(data, contact_key, ("ad",))
        hata = "\"Ad Soyad\" sütunu olan dolu bir sayfa bulunamadı."
    if not rows:
        raise ValueError("Bu dosyada " + hata[0].lower() + hata[1:])
    return st.import_records(t, rows)


# ------------------------------------------------------------------ Word belgeleri
def minutes_doc(st, i):
    t = next((x for x in st.modules()["toplanti"] if x["id"] == int(i)), None)
    if not t:
        raise ValueError("Bu kayıt bulunamadı.")
    eg = t["tur"] == "egitim"
    durum = {r["id"]: r["durum"] for r in st.all()}

    def govde(run, p, table, _):
        bilgi = [("Tarih", A.tr_date(t["tarih"], True) + (f", {t['saat']}" if t["saat"] else "")), ("Süre", A.fmt_sure(t["sure"]) if t["sure"] else ""),
                 ("Yer", t["yer"]), ("Firma", t["firma"]), ("Modül / ürün", t["modul"]), ("Eğitmen" if eg else "Yöneten", t["yoneten"]), ("Bağlantı", t["link"])]
        g = [p(run(k + ": ", True), run(v), after=40) for k, v in bilgi if v]
        h = lambda b: p(run(b), style="Heading1")
        if t["katilimcilar"]:
            g += [h("Katılımcılar"), table([6700, 3000], ["Ad soyad", "Katılım"],
                                           [[([run(k["ad"])],), ([run("Katıldı" if k["katildi"] else "Katılmadı")],)] for k in t["katilimcilar"]])]
        for b, k in (("Konular" if eg else "Gündem", "gundem"), ("Notlar", "notlar")):
            if t[k]:
                g += [h(b), p(run(t[k]))]
        if t["kararlar"]:
            g.append(h("Alınan kararlar"))
            g += [p(run(f"{n}. {s}"), after=40) for n, s in enumerate((x.strip() for x in t["kararlar"].split("\n") if x.strip()), 1)]
        if t["aksiyonlar"]:
            g += [h("Yapılacaklar"), table([4700, 2100, 1400, 1500], ["İş", "Sorumlu", "Termin", "Durum"], [
                [([run(a["metin"])],), ([run(a["kisi"])],), ([run(f"{date.fromisoformat(a['termin']):%d.%m.%Y}" if a["termin"] else "")],),
                 ([run(durum.get(a["is_id"], ""))],)] for a in t["aksiyonlar"]])]
        return g
    tur = "EĞİTİM KAYDI" if eg else "TOPLANTI TUTANAĞI"
    return (f"{'Eğitim Kaydı' if eg else 'Toplantı Tutanağı'} {t['tarih']} {t['baslik']}",
            A.make_docx({"tur_adi": tur, "baslik": t["baslik"], "ayar": st.settings(), "govde": govde, "resimler": []}))


def guide_doc(st, i):
    b = next((x for x in st.modules()["bilgi"] if x["id"] == int(i)), None)
    if not b:
        raise ValueError("Bu kayıt bulunamadı.")
    resimler = []
    for e in st.files():
        if e["tur"] == "bilgi" and e["is_id"] == b["id"] and e["ad"].lower().endswith((".png", ".jpg", ".jpeg")):
            r = A.fit_image(st.file_path(e["id"]), 600, 700)
            if r:
                resimler.append((e["ad"], r))

    def govde(run, p, table, _):
        g, h = [], lambda x: p(run(x), style="Heading1")
        if b["modul"]:
            g.append(p(run("Modül / ekran: ", True), run(b["modul"])))
        if b["sorun"]:
            g += [h("Sorun"), p(run(b["sorun"]))]
        g.append(h({"cozum": "Çözüm adımları", "sql": "Sorgu", "not": "Açıklama"}[b["tur"]]))
        if b["tur"] == "cozum":
            g += [p(run(f"{n}. {s}"), after=60) for n, s in enumerate(steps(b["icerik"]), 1)]
        else:
            g.append(p(run(b["icerik"])))
        if resimler:
            g.append(h("Ekran görüntüleri"))
            for n, (_ad, r) in enumerate(resimler, 1):
                g += [p(A.inline_image(r, f"rIdR{n}", n + 1), after=60), p(run(f"Görsel {n}", color="5A6780"), after=160)]
        return g
    return ("Rehber " + b["baslik"], A.make_docx({"tur_adi": "REHBER", "baslik": b["baslik"], "ayar": st.settings(), "govde": govde,
                                                   "resimler": [r for _, r in resimler]}))


def steps(s):
    """Her satır bir adım; kullanıcının yazdığı "1." ya da "-" işaretleri atılır."""
    return [x for x in (re.sub(r"^\s*(\d{1,2}[.)]\s+|[-•*]\s+)", "", l).strip() for l in s.split("\n")) if x]


# ------------------------------------------------------------------ adresler
def post(st, path, q, body, d):
    """Bölümlere ait adresleri karşılar; kendisine ait değilse None döndürür."""
    t = (d or q).get("tablo")
    if path.startswith("/api/kayit") and t not in ALANLAR:
        raise ValueError("Geçersiz bölüm.")
    if path == "/api/kayit":
        return {"id": st.save_record(t, d["veri"])}
    if path == "/api/kayit-sil":
        st.delete_record(t, d["id"])
    elif path == "/api/kayit-geri":
        st.undelete_record(t, d["veri"])
    elif path == "/api/kayit-aktar":
        if t == "bilgi":
            raise ValueError("Bilgi bankasına Excel'den aktarma yok.")
        return import_excel(st, t, body)
    elif path == "/api/bilgi-kullan":
        st.used(d["id"])
    elif path == "/api/rehber-doldur":
        return {"yeni": st.people_from_tasks()}
    elif path == "/api/baglanti-ac":
        adres = str(d.get("adres") or "")
        if not re.fullmatch(r"(https?://|mailto:)[^\s\"<>]{3,2000}", adres):
            raise ValueError("Bağlantı geçerli değil.")
        if not os.environ.get("ISLERIM_TEST"):
            os.startfile(adres)
    elif path == "/api/belge":
        ad, veri = (guide_doc if d.get("ne") == "bilgi" else minutes_doc)(st, d["id"])
        yol = A.write_report(ad, "docx", veri)
        if not os.environ.get("ISLERIM_TEST"):
            os.startfile(yol)
        return {"dosya": os.path.basename(yol)}
    else:
        return None
    return {"ok": 1}
