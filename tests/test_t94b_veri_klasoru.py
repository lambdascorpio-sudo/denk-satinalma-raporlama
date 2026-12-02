"""Tur 94-B — kurulum temeli: veri klasörü tek kaynak, güncelleme öncesi yedek, sunucu kipi, ağ adresleri.

Veri klasörü önceliği: DENK_VERI > denk.ini [program] veri_klasoru > <program>/data (geriye uyum).
Modül düzeyinde çözülen yollar (DB_PATH, UPLOAD_DIR) ayrı süreçte sınanır (içe aktarma anı).
"""
import json
import logging
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request

import pytest
from fastapi.testclient import TestClient

import app.config as config
import app.database as database
import app.main as main_mod
from app import sunucu
from app.services import backup

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
YENI_SIFRE = "Test-Sifre-2026"


@pytest.fixture(autouse=True)
def _veri_ortami_temiz(monkeypatch):
    monkeypatch.delenv("DENK_VERI", raising=False)


def _ini(metin: str):
    with open(config.INI_PATH, "w", encoding="utf-8") as f:
        f.write(metin)


# ── 1. Veri klasörü önceliği ─────────────────────────────────────────────────

def test_varsayilan_eski_yer_program_data():
    assert config.veri_klasoru_coz() == (os.path.join(ROOT, "data"), "varsayilan")


def test_ini_veri_klasoru(tmp_path):
    hedef = tmp_path / "ini-veri"
    _ini(f"[program]\nveri_klasoru = {hedef}\n")
    assert config.veri_klasoru_coz() == (str(hedef), "denk.ini")


def test_ortam_degiskeni_ini_yi_ezer(tmp_path, monkeypatch):
    _ini(f"[program]\nveri_klasoru = {tmp_path / 'ini-veri'}\n")
    monkeypatch.setenv("DENK_VERI", str(tmp_path / "ortam-veri"))
    assert config.veri_klasoru_coz() == (str(tmp_path / "ortam-veri"), "ortam")


@pytest.mark.skipif(os.name != "nt", reason="Windows yolu: %DEGISKEN% açılımı yalnız Windows'ta (program yalnız Windows)")
def test_ini_ortam_degiskeni_acilir_goreli_yol_programa_gore(tmp_path, monkeypatch):
    monkeypatch.setenv("DENK_T94B_KOK", str(tmp_path))
    _ini("[program]\nveri_klasoru = %DENK_T94B_KOK%\\Denk Satınalma Raporlama\n")
    assert config.veri_klasoru_coz()[0] == os.path.join(str(tmp_path), "Denk Satınalma Raporlama")
    _ini("[program]\nveri_klasoru = baska-veri\n")
    assert config.veri_klasoru_coz()[0] == os.path.join(ROOT, "baska-veri")


def test_cozulemeyen_klasor_sessizce_varsayilana_dusmez():
    _ini("[program]\nveri_klasoru = %DENK_T94B_YOK_DEGISKEN%\\veri\n")
    with pytest.raises(config.YayinHatasi, match="ortam değişkeni bulunamadı"):
        config.veri_klasoru_coz()
    _ini("[program\nveri_klasoru = x\n")          # bozuk dosya
    with pytest.raises(config.YayinHatasi):
        config.veri_klasoru_coz()


def _alt_ortam(env_ek: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("DENK_VERI", "DENK_PROFIL", "SECURE_COOKIES")}
    env.update(env_ek)
    env["DENK_ZAMANLAYICI"] = "0"
    return env


def _ini_yalitimi(ini: str) -> str:
    """Alt süreç kökteki gerçek denk.ini'yi OKUMAZ: app.database içe aktarılmadan önce ini yolu değiştirilir."""
    return f"import app.config as _c\n_c.INI_PATH = {ini!r}\n"


def _yollar(env_ek: dict, kod: str, ini: str) -> dict:
    r = subprocess.run([sys.executable, "-c", _ini_yalitimi(ini) + kod], cwd=ROOT, env=_alt_ortam(env_ek),
                       capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


_YOL_KODU = """
import json, os
import app.database as d
from app.routers import import_
from app.services import backup, pano_ozet, yeniden_esleme, rapor_paylasim
{ek}
print(json.dumps({{"db": os.path.abspath(d.DB_PATH), "kaynak": d.VERI_KAYNAGI, "uploads": os.path.abspath(import_.UPLOAD_DIR),
                  "yedek": backup.backup_dir(), "pano": pano_ozet.varsayilan_yol(), "yukleme": yeniden_esleme.klasor(),
                  "gelen": rapor_paylasim.klasor()}}))
"""


def test_tum_veri_yollari_yeni_klasorde_olusur(tmp_path):
    veri = str(tmp_path / "Denk Veri")
    ek = "d.init_db(program_acilisi=True)\nbackup.create_backup('elle')"
    y = _yollar({"DENK_VERI": veri}, _YOL_KODU.format(ek=ek), str(tmp_path / "yok.ini"))
    assert y["kaynak"] == "ortam"
    for anahtar in ("db", "uploads", "yedek", "pano", "yukleme", "gelen"):
        assert os.path.abspath(y[anahtar]).startswith(veri + os.sep), (anahtar, y[anahtar])
    assert os.path.isfile(os.path.join(veri, "procurement.db"))
    assert os.path.isdir(os.path.join(veri, "uploads"))
    assert [f for f in os.listdir(os.path.join(veri, "yedekler")) if f.endswith("-elle.db")]
    # yeni kurulum: güncelleme öncesi yedek YOK (yedeklenecek veri yoktu)
    assert not [f for f in os.listdir(os.path.join(veri, "yedekler")) if "guncelleme-oncesi" in f]


def test_ayarsiz_kurulum_eski_yerleri_kullanir(tmp_path):
    # yalnız yol okunur; gerçek data/ dosyasına dokunulmaz; geliştiricinin kök denk.ini'si sonucu değiştirmez
    y = _yollar({}, _YOL_KODU.format(ek=""), str(tmp_path / "yok.ini"))
    assert y["kaynak"] == "varsayilan"
    assert y["db"] == os.path.join(ROOT, "data", "procurement.db")
    assert y["yedek"] == os.path.join(ROOT, "data", "yedekler")
    assert y["uploads"] == os.path.join(ROOT, "uploads")


# ── 2. Güncelleme öncesi yedek ───────────────────────────────────────────────

def _surum(monkeypatch, s):
    monkeypatch.setattr(database, "program_surumu", lambda: s)


def _guncelleme_yedekleri():
    return [b for b in backup.list_backups() if b["reason"].startswith("guncelleme-oncesi")]


def _kayitli(db_path):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT value FROM settings WHERE key='program_surumu'").fetchone()[0]
    finally:
        c.close()


def test_surum_degisince_gocten_once_yedek(db_path, monkeypatch):
    _surum(monkeypatch, "1.0")
    database.init_db(program_acilisi=True)              # yeni kurulum: yedek yok
    assert _guncelleme_yedekleri() == [] and _kayitli(db_path) == "1.0"

    _surum(monkeypatch, "1.1")
    asil, gorulen = database._migrate, []

    def izle(conn):
        gorulen.append([b["reason"] for b in _guncelleme_yedekleri()])
        return asil(conn)
    monkeypatch.setattr(database, "_migrate", izle)
    database.init_db(program_acilisi=True)
    assert gorulen == [["guncelleme-oncesi-1-0"]]       # yedek _migrate çağrılmadan ÖNCE vardı
    assert _kayitli(db_path) == "1.1"
    yedek = os.path.join(backup.backup_dir(), _guncelleme_yedekleri()[0]["name"])
    c = sqlite3.connect(yedek)
    try:
        assert c.execute("SELECT value FROM settings WHERE key='program_surumu'").fetchone()[0] == "1.0"
    finally:
        c.close()


def test_surum_ayniyken_yedek_yok(db_path, monkeypatch):
    _surum(monkeypatch, "2.0")
    database.init_db(program_acilisi=True)
    database.init_db(program_acilisi=True)
    assert _guncelleme_yedekleri() == []


def test_geri_donus_init_db_surum_yedegi_almaz_ama_surumu_yazar(db_path, monkeypatch):
    _surum(monkeypatch, "1.0")
    database.init_db()
    _surum(monkeypatch, "1.1")
    database.init_db()                                   # restore_backup / fabrika yolu: program_acilisi=False
    assert _guncelleme_yedekleri() == [] and _kayitli(db_path) == "1.1"


def test_surum_kaydi_olmayan_eski_veritabani_yedeklenir(db_path, monkeypatch):
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("DELETE FROM settings WHERE key='program_surumu'")
    c.commit()
    c.close()
    _surum(monkeypatch, "1.0")
    database.init_db(program_acilisi=True)
    assert [b["reason"] for b in _guncelleme_yedekleri()] == ["guncelleme-oncesi-ilk"]


def test_yedek_alinamazsa_goc_yapilmaz(db_path, monkeypatch):
    _surum(monkeypatch, "1.0")
    database.init_db()
    _surum(monkeypatch, "1.1")

    def bozuk(*a, **k):
        raise backup.BackupError("Diskte yedek için yeterli boş alan yok")
    monkeypatch.setattr(backup, "create_backup", bozuk)
    cagrildi = []
    monkeypatch.setattr(database, "_migrate", lambda conn: cagrildi.append(1))
    with pytest.raises(RuntimeError, match="Güncelleme öncesi yedek alınamadı"):
        database.init_db(program_acilisi=True)
    assert cagrildi == [] and _kayitli(db_path) == "1.0"


def test_guncelleme_yedeklerinin_en_yeni_ucu_kalir(db_path, monkeypatch):
    _surum(monkeypatch, "1.0")
    database.init_db()
    elle = backup.create_backup("elle")["name"]
    for s in ("1.1", "1.2", "1.3"):
        _surum(monkeypatch, s)
        database.init_db(program_acilisi=True)
    assert [b["reason"] for b in _guncelleme_yedekleri()] == [
        "guncelleme-oncesi-1-2", "guncelleme-oncesi-1-1", "guncelleme-oncesi-1-0"]
    _surum(monkeypatch, "1.4")                          # 4. yedek: en eskisi (1-0) silinir
    database.init_db(program_acilisi=True)
    assert [b["reason"] for b in _guncelleme_yedekleri()] == [
        "guncelleme-oncesi-1-3", "guncelleme-oncesi-1-2", "guncelleme-oncesi-1-1"]
    assert elle in [b["name"] for b in backup.list_backups()]     # diğer yedeklere dokunulmaz


def test_saat_geri_alininca_yeni_guncelleme_yedegi_silinmez(db_path, monkeypatch):
    """Saat geri alınmış: diskte İLERİ tarihli 3 eski güncelleme yedeği var → yeni yedek sıralamada en sonda kalır;
    budama onu yine de silmez (kalan kontenjan eskilerin en yeni ikisine)."""
    _surum(monkeypatch, "1.0")
    database.init_db()
    d = backup.backup_dir()
    os.makedirs(d, exist_ok=True)
    ileri = [f"procurement-2099010{g}-120000-guncelleme-oncesi-0-{g}.db" for g in (1, 2, 3)]
    for ad in ileri:
        with open(os.path.join(d, ad), "wb") as f:
            f.write(b"uydurma")
    _surum(monkeypatch, "1.1")
    yeni = database.guncelleme_oncesi_yedek("1.1")
    kalan = [b["name"] for b in _guncelleme_yedekleri()]
    assert yeni in kalan and os.path.isfile(os.path.join(d, yeni))
    assert sorted(kalan) == sorted([yeni, ileri[2], ileri[1]])       # en eski ileri tarihli (0-1) budandı


def test_uygulama_acilisi_surum_yedegi_alir(db_path, monkeypatch):
    _surum(monkeypatch, "1.0")
    database.init_db()
    _surum(monkeypatch, "1.1")
    with TestClient(main_mod.app):
        pass
    assert [b["reason"] for b in _guncelleme_yedekleri()] == ["guncelleme-oncesi-1-0"]


# ── 3. Sunucu kipi ───────────────────────────────────────────────────────────

def test_port_ini_den_okunur():
    assert config.yukle().port == 9000
    _ini("[yayin]\nprofil = yerel\n[program]\nport = 9123\n")
    assert config.yukle().port == 9123
    assert config.erisim_adresleri(config.yukle()) == ["http://127.0.0.1:9123/"]
    _ini("[program]\nport = doksan\n")
    with pytest.raises(config.YayinHatasi, match="port"):
        config.yukle()


@pytest.mark.skipif(os.name != "nt", reason="Windows yolu: C:\\Veri yalnız Windows'ta mutlak (program yalnız Windows)")
def test_ayarlar_yayin_yazimi_program_bolumunu_korur():
    _ini("[program]\nport = 9124\nveri_klasoru = C:\\Veri\n")
    config.ini_yaz("ozel-ag")
    assert config.yukle().port == 9124 and config.veri_klasoru_coz()[0] == "C:\\Veri"


def _bos_kapi() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture
def gunluk_geri_al():
    kok = logging.getLogger()
    eski = (list(kok.handlers), kok.level)
    yield
    for h in list(kok.handlers):                     # dictConfig kök işleyicileri değiştirir → eski hâle dön
        if h not in eski[0]:
            kok.removeHandler(h)
            h.close()
    for h in eski[0]:
        if h not in kok.handlers:
            kok.addHandler(h)
    kok.setLevel(eski[1])


def test_kapi_doluysa_turkce_hata_gunlukte(db_path, gunluk_geri_al):
    dinleyici = socket.socket()
    dinleyici.bind(("127.0.0.1", 0))
    dinleyici.listen(1)
    port = dinleyici.getsockname()[1]
    try:
        _ini(f"[program]\nport = {port}\n")
        assert sunucu.calistir() == 2
    finally:
        dinleyici.close()
    gunluk = os.path.join(os.path.dirname(db_path), "logs", "denk-sunucu.log")
    for h in logging.getLogger().handlers:
        h.flush()
    assert f"Kapı {port} kullanımda" in open(gunluk, encoding="utf-8").read()
    assert not os.path.exists(os.path.join(os.path.dirname(db_path), sunucu.PID_ADI))


def test_sunucu_baslar_durdur_ile_duzgun_kapanir(db_path, gunluk_geri_al):
    port = _bos_kapi()
    _ini(f"[program]\nport = {port}\n")
    sonuc = []
    t = threading.Thread(target=lambda: sonuc.append(sunucu.calistir()), daemon=True)
    t.start()
    pid = os.path.join(os.path.dirname(db_path), sunucu.PID_ADI)
    son = time.monotonic() + 60
    while time.monotonic() < son and not (os.path.isfile(pid) and sunucu.dinleniyor_mu("127.0.0.1", port)):
        time.sleep(0.2)
    assert sunucu.dinleniyor_mu("127.0.0.1", port), "sunucu açılmadı"
    assert json.load(open(pid, encoding="utf-8"))["port"] == port
    assert sunucu.durdur(bekle_sn=30) == 0
    t.join(30)
    assert sonuc == [0] and not os.path.exists(pid)
    assert not sunucu.dinleniyor_mu("127.0.0.1", port)


def test_durdur_calismayan_sunucu_ve_eski_pid(db_path):
    assert sunucu.durdur(bekle_sn=1) == 0
    pid = os.path.join(os.path.dirname(db_path), sunucu.PID_ADI)
    os.makedirs(os.path.dirname(pid), exist_ok=True)
    with open(pid, "w", encoding="utf-8") as f:
        json.dump({"pid": 999999, "host": "127.0.0.1", "port": _bos_kapi()}, f)
    assert sunucu.durdur(bekle_sn=1) == 0 and not os.path.exists(pid)


def test_sunucu_modulu_gercekten_acilir_gunluge_yazar_ve_durur(tmp_path):
    """Gerçek giriş noktası (sunucu.main) ayrı süreçte: uvicorn günlük sözlüğünü kabul eder (KeyError 'default'
    yok), istek satırı dönen dosyaya düşer, --durdur ile çıkış 0."""
    port = _bos_kapi()
    ini = tmp_path / "denk.ini"
    ini.write_text(f"[program]\nport = {port}\n", encoding="utf-8")
    veri = tmp_path / "veri"
    env = _alt_ortam({"DENK_VERI": str(veri)})
    kod = _ini_yalitimi(str(ini)) + "import sys\nfrom app import sunucu\nsys.exit(sunucu.main(sys.argv[1:]))\n"
    hata = open(tmp_path / "stderr.txt", "w", encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-c", kod], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=hata)
    try:
        son = time.monotonic() + 90
        while time.monotonic() < son and p.poll() is None and not sunucu.dinleniyor_mu("127.0.0.1", port):
            time.sleep(0.3)
        assert p.poll() is None and sunucu.dinleniyor_mu("127.0.0.1", port), \
            (p.poll(), (tmp_path / "stderr.txt").read_text(encoding="utf-8"))
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/auth/me", timeout=10)
        except urllib.error.HTTPError:
            pass
        d = subprocess.run([sys.executable, "-c", kod, "--durdur"], cwd=ROOT, env=env, capture_output=True,
                           text=True, encoding="utf-8", timeout=90)
        assert d.returncode == 0 and "Sunucu durduruldu." in d.stdout, (d.stdout, d.stderr)
        assert p.wait(30) == 0
    finally:
        if p.poll() is None:
            p.kill()
        hata.close()
    gunluk = (veri / "logs" / "denk-sunucu.log").read_text(encoding="utf-8")
    assert "Application startup complete" in gunluk
    assert '"GET /api/auth/me HTTP/1.1"' in gunluk
    assert "Sunucu durdu." in gunluk
    assert not (veri / sunucu.PID_ADI).exists()


def test_sunucu_kurulum_hatasi_gunluge_turkce_ve_traceback(db_path, gunluk_geri_al, monkeypatch):
    import uvicorn
    _ini(f"[program]\nport = {_bos_kapi()}\n")

    def bozuk(*a, **k):
        raise KeyError("default")
    monkeypatch.setattr(uvicorn, "Config", bozuk)
    assert sunucu.calistir() == 1
    for h in logging.getLogger().handlers:
        h.flush()
    metin = open(os.path.join(os.path.dirname(db_path), "logs", "denk-sunucu.log"), encoding="utf-8").read()
    assert "Sunucu başlatılamadı: sunucu ayarları kurulamadı" in metin
    assert "Traceback" in metin and "KeyError: 'default'" in metin
    assert not os.path.exists(os.path.join(os.path.dirname(db_path), sunucu.PID_ADI))


def _aile_kapisi(aile, adres):
    if aile == socket.AF_INET6 and not socket.has_ipv6:
        pytest.skip("IPv6 yok")
    s = socket.socket(aile, socket.SOCK_STREAM)
    try:
        s.bind((adres, 0))
    except OSError:
        s.close()
        pytest.skip(f"{adres} bağlanamıyor (IPv6 kapalı)")
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.mark.parametrize("host,aile", [("127.0.0.1", socket.AF_INET), ("0.0.0.0", socket.AF_INET),
                                       ("::1", socket.AF_INET6), ("::", socket.AF_INET6)])
def test_kapi_yoklamasi_ipv4_ve_ipv6(host, aile):
    port = _aile_kapisi(aile, host)
    assert sunucu.kapi_bos_mu(host, port), f"{host}:{port} boşken dolu dendi"
    d = socket.socket(aile, socket.SOCK_STREAM)
    d.bind((host, port))
    d.listen(8)                                          # her yoklama kabul edilmemiş bir bağlantı bırakır
    try:
        assert not sunucu.kapi_bos_mu(host, port), f"{host}:{port} dinlenirken boş dendi"
        assert sunucu.dinleniyor_mu(host, port)
    finally:
        d.close()


def _pid_dosyasi(db_path, pid, port):
    yol = os.path.join(os.path.dirname(db_path), sunucu.PID_ADI)
    with open(yol, "w", encoding="utf-8") as f:
        json.dump({"pid": pid, "host": "127.0.0.1", "port": port}, f)
    return yol


@pytest.mark.skipif(os.name != "nt", reason="kapıyı dinleyen süreç netstat ile (Windows)")
def test_durdur_kapanmayinca_ilgisiz_pid_anilmaz(db_path, capsys):
    dinleyici = socket.socket()
    dinleyici.bind(("127.0.0.1", 0))
    dinleyici.listen(1)
    port = dinleyici.getsockname()[1]
    try:
        yol = _pid_dosyasi(db_path, 999999, port)        # eski numara; kapıyı bu test süreci tutuyor
        assert sunucu.durdur(bekle_sn=0.5) == 3
    finally:
        dinleyici.close()
    cikti = capsys.readouterr().out
    assert "999999" not in cikti and "Görev Yöneticisi" not in cikti
    assert "başka bir program" in cikti
    assert not os.path.exists(yol) and not os.path.exists(sunucu.dur_yolu())


@pytest.mark.skipif(os.name != "nt", reason="kapıyı dinleyen süreç netstat ile (Windows)")
def test_durdur_kapanmayinca_kapiyi_dinleyen_pid_anilir(db_path, capsys):
    dinleyici = socket.socket()
    dinleyici.bind(("127.0.0.1", 0))
    dinleyici.listen(1)
    port = dinleyici.getsockname()[1]
    try:
        yol = _pid_dosyasi(db_path, os.getpid(), port)
        assert sunucu.durdur(bekle_sn=0.5) == 3
    finally:
        dinleyici.close()
        sunucu._sil(sunucu.dur_yolu())
    assert f"pid {os.getpid()}" in capsys.readouterr().out
    assert os.path.exists(yol)


def test_durdur_kapanan_canli_sunucunun_pid_dosyasini_silmez(db_path, capsys):
    """uvicorn kapanırken önce dinleyiciyi kapatır, açık istekleri bekler: pid'deki süreç CANLI ama kapıyı dinleyen
    yok → 'kapanıyor', pid ve durdurma dosyaları kalır, sıfırdan farklı kod."""
    yol = _pid_dosyasi(db_path, os.getpid(), _bos_kapi())   # kendi (canlı) sürecimiz; kapıyı kimse dinlemiyor
    dur = sunucu.dur_yolu()
    with open(dur, "w", encoding="utf-8") as f:
        f.write(str(os.getpid()))
    try:
        assert sunucu.surec_canli_mi(os.getpid(), os.path.getmtime(yol)) is True
        assert sunucu.surec_canli_mi(999999) is False
        assert sunucu.durdur(bekle_sn=0.5) == 3
        assert "kapanıyor" in capsys.readouterr().out
        assert os.path.exists(yol) and os.path.exists(dur)
    finally:
        sunucu._sil(yol)
        sunucu._sil(dur)


def test_durdur_beklemede_dinleyici_kapanip_surec_yasiyorsa_silmez(db_path, capsys, monkeypatch):
    """30 sn bekleme bitti, netstat boş küme (dinleyici kapandı) ama süreç canlı → 'başka program' DEĞİL, 'kapanıyor'."""
    yol = _pid_dosyasi(db_path, os.getpid(), _bos_kapi())
    monkeypatch.setattr(sunucu, "dinleniyor_mu", lambda h, p: True)       # durdurma isteği anında dinleniyordu
    monkeypatch.setattr(sunucu, "_kapiyi_dinleyen_pidler", lambda p: set())
    try:
        assert sunucu.durdur(bekle_sn=0.5) == 3
        cikti = capsys.readouterr().out
        assert "kapanıyor" in cikti and "başka bir program" not in cikti
        assert os.path.exists(yol) and os.path.exists(sunucu.dur_yolu())
    finally:
        sunucu._sil(yol)
        sunucu._sil(sunucu.dur_yolu())


# ── 4. Ayarlar › Sistem › Yayın: diğer bilgisayarlardan adresler ───────────────

def _giris(c, kullanici="admin", sifre="admin123", yeni=YENI_SIFRE):
    assert c.post("/api/auth/login", json={"username": kullanici, "password": sifre}).status_code == 200
    assert c.post("/api/auth/change-password", json={"old_password": sifre, "new_password": yeni}).status_code == 200


def test_ag_adresleri_ozel_ag_de_yalniz_admin(db_path):
    _ini("[yayin]\nprofil = ozel-ag\n[program]\nport = 9131\n")
    with TestClient(main_mod.app) as c:
        _giris(c)
        b = c.get("/api/settings/yayin").json()
        adresler = b["ag_adresleri"]
        assert adresler and adresler[0] == f"http://{socket.gethostname()}:9131/app"
        assert all(a.startswith("http://") and a.endswith(":9131/app") for a in adresler)
        assert "http://127.0.0.1:9131/app" not in adresler
        c.post("/api/auth/users", json={"username": "izle", "password": "Gecici-1234", "role": "viewer"})
        c.post("/api/auth/logout")
        _giris(c, "izle", "Gecici-1234", "Izleyici-Sifre-26")
        assert c.get("/api/settings/yayin").status_code == 403


def test_ag_adresleri_yerel_de_bos(admin_client):
    assert admin_client.get("/api/settings/yayin").json()["ag_adresleri"] == []
