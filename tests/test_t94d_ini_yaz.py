"""Tur 94-D: kurulumda sunucu LocalService ile koşar, program klasörüne denk.ini.tmp açamaz → ini_yaz yerinde yazar;
yarıda hata eski içeriği geri koyar ve hatayı yükseltir."""
import builtins
import os

import pytest

from app import config

ESKI = "[yayin]\nprofil = yerel\n\n[program]\nport = 9124\nveri_klasoru = C:\\Veri\n"


@pytest.fixture
def ini(tmp_path):
    yol = tmp_path / "denk.ini"
    yol.write_text(ESKI, encoding="utf-8")
    return str(yol)


def _tmp_engelli(monkeypatch, yazma_hatasi=False):
    gercek = builtins.open

    class YarimKalan:
        def __init__(self, f):
            self._f = f

        def write(self, s):
            self._f.write(s[: len(s) // 2])
            self._f.flush()
            raise OSError("disk dolu")

        def __getattr__(self, ad):
            return getattr(self._f, ad)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return self._f.__exit__(*a)

    def sahte(yol, mod="r", *a, **k):
        if str(yol).endswith(".tmp"):
            raise PermissionError(13, "Erişim engellendi", str(yol))
        f = gercek(yol, mod, *a, **k)
        return YarimKalan(f) if yazma_hatasi and mod == "r+" else f

    monkeypatch.setattr(config, "open", sahte, raising=False)


@pytest.mark.skipif(os.name != "nt", reason="Windows yolu: C:\\Veri yalnız Windows'ta mutlak (program yalnız Windows)")
def test_tmp_acilamazsa_yerinde_yazar(ini, monkeypatch, tmp_path):
    monkeypatch.delenv("DENK_VERI", raising=False)
    with monkeypatch.context() as m:
        _tmp_engelli(m)
        config.ini_yaz("ozel-ag", ini_path=ini)
    assert config.yukle(ini).profil == "ozel-ag"
    assert config.yukle(ini).port == 9124
    assert config.veri_klasoru_coz(ini)[0] == "C:\\Veri"
    assert not (tmp_path / "denk.ini.tmp").exists()


def test_yerinde_yazma_yarida_kalirsa_eski_icerik_kalir(ini, monkeypatch):
    with open(ini, "rb") as f:
        once = f.read()
    with monkeypatch.context() as m:
        _tmp_engelli(m, yazma_hatasi=True)
        with pytest.raises(OSError, match="disk dolu"):
            config.ini_yaz("ozel-ag", ini_path=ini)
    with open(ini, "rb") as f:
        assert f.read() == once
    assert config.yukle(ini).profil == "yerel"


ESKI_UZUN = ("; elle yazılmış uzun açıklama satırı, yeni içerikte yok — artık satır kalırsa yakalanır " * 3 + "\n"
             "[yayin]\nprofil = yerel\nizinli_alanlar = " + ", ".join(f"a{i}.ornek.com" for i in range(40)) + "\n\n"
             "[program]\nport = 9124\nveri_klasoru = C:\\Veri\n")


def test_yerinde_yazma_kisa_icerikte_artik_birakmaz(tmp_path, monkeypatch):
    """B6: yeni içerik eskisinden KISA; truncate olmasa eski dosyanın kuyruğu sonda kalırdı."""
    monkeypatch.delenv("DENK_VERI", raising=False)
    yerinde = tmp_path / "yerinde" / "denk.ini"
    olagan = tmp_path / "olagan" / "denk.ini"
    for y in (yerinde, olagan):
        y.parent.mkdir()
        y.write_text(ESKI_UZUN, encoding="utf-8")
    config.ini_yaz("ozel-ag", izinli_alanlar=[], ini_path=str(olagan))
    with monkeypatch.context() as m:
        _tmp_engelli(m)
        config.ini_yaz("ozel-ag", izinli_alanlar=[], ini_path=str(yerinde))
    sonuc = yerinde.read_bytes()
    assert len(sonuc) < len(ESKI_UZUN.encode("utf-8"))
    assert sonuc == olagan.read_bytes()
    assert config.yukle(str(yerinde)).izinli_alanlar == ()


@pytest.mark.parametrize("deger", [r"\\saldirgan\paylas", "//saldirgan/paylas", r"\\?\UNC\saldirgan\paylas\veri",
                                   r"\\.\UNC\saldirgan\paylas"])
def test_veri_klasoru_ag_yolu_reddedilir(tmp_path, monkeypatch, deger):
    """B1/B2 savunma derinliği: ini'de ya da DENK_VERI'de UNC yol → YayinHatasi (sessizce ağa yazılmaz)."""
    monkeypatch.delenv("DENK_VERI", raising=False)
    ini = tmp_path / "denk.ini"
    ini.write_text(f"[program]\nveri_klasoru = {deger}\n", encoding="utf-8")
    with pytest.raises(config.YayinHatasi, match="ağ yolu"):
        config.veri_klasoru_coz(str(ini))
    monkeypatch.setenv("DENK_VERI", deger)
    with pytest.raises(config.YayinHatasi, match="ağ yolu"):
        config.veri_klasoru_coz(str(tmp_path / "yok.ini"))


@pytest.mark.skipif(os.name != "nt", reason="sürücü harfi ve %DEGISKEN% yalnız Windows'ta")
def test_ag_surucusu_ve_degiskenle_unc_reddedilir(tmp_path, monkeypatch):
    monkeypatch.delenv("DENK_VERI", raising=False)
    turler = {"Z:\\": config.DRIVE_REMOTE, "D:\\": 3}
    monkeypatch.setattr(config, "_surucu_turu", lambda kok: turler.get(kok.upper(), 3))
    ini = tmp_path / "denk.ini"
    ini.write_text("[program]\nveri_klasoru = Z:\\Denk\n", encoding="utf-8")
    with pytest.raises(config.YayinHatasi, match="ağ sürücüsünde"):
        config.veri_klasoru_coz(str(ini))
    ini.write_text("[program]\nveri_klasoru = D:\\Denk\n", encoding="utf-8")
    assert config.veri_klasoru_coz(str(ini)) == ("D:\\Denk", "denk.ini")
    monkeypatch.setenv("DENK_T94D_PAYLAS", r"\\saldirgan\paylas")
    ini.write_text("[program]\nveri_klasoru = %DENK_T94D_PAYLAS%\\veri\n", encoding="utf-8")
    with pytest.raises(config.YayinHatasi, match="ağ yolu"):
        config.veri_klasoru_coz(str(ini))


@pytest.mark.skipif(os.name != "nt", reason="GetDriveTypeW yalnız Windows'ta")
def test_surucu_turu_gercek_yerel_surucu():
    assert config._surucu_turu(os.environ.get("SystemDrive", "C:") + "\\") not in (0, config.DRIVE_REMOTE)
