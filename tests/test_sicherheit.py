"""Schutz vor fremden Webseiten und vor Pfaden außerhalb des Datenordners.

Braucht zusätzlich httpx (nur für Tests).
"""

import os
import tempfile

os.environ.setdefault("ERECHNUNG_DATA_DIR", tempfile.mkdtemp())

import pytest

pytest.importorskip("httpx")
from fastapi.testclient import TestClient

from app import config, main
from app.sicherheit import freier_stamm, sicherer_dateiname

EIGEN = {"Origin": "http://127.0.0.1:8765"}
FREMD = {"Origin": "https://boese.example"}


@pytest.fixture
def client():
    return TestClient(main.app, base_url="http://127.0.0.1:8765", follow_redirects=False)


@pytest.fixture
def firma():
    return config.create_company({
        "display_name": "Schutz GmbH", "seller_iban": "DE89370400440532013000",
        "smtp_host": "mail.example", "smtp_pass": "geheim"})


def test_fremder_host(client):
    assert client.get("/ueber").status_code == 200
    assert client.get("/ueber", headers={"Host": "boese.example:8765"}).status_code == 403


@pytest.mark.parametrize("kopf", [FREMD, {"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"},
                                  {"Origin": "http://127.0.0.1:9999"}])
def test_fremde_seite_schreibt_nicht(client, firma, kopf):
    r = client.post(f"/firmen/{firma.slug}", headers=kopf, data={"seller_iban": "XX"})
    assert r.status_code == 403
    assert config.get_company(firma.slug).seller_iban == "DE89370400440532013000"


def test_eigene_seite_behaelt_passwort(client, firma):
    r = client.post(f"/firmen/{firma.slug}", headers=EIGEN,
                    data={"seller_name": "Neu", "smtp_host": "mail.example", "smtp_pass": ""})
    assert r.status_code == 303
    c = config.get_company(firma.slug)
    assert (c.seller_name, c.smtp_pass) == ("Neu", "geheim")
    assert "geheim" not in client.get(f"/firmen/{firma.slug}").text


def test_firmendaten_nicht_abrufbar(client, firma):
    for pfad in ("seller.json", "branding/../seller.json", "branding/%2e%2e%5cseller.json"):
        assert client.get(f"/data/{firma.slug}/{pfad}").status_code == 404
    (firma.assets_dir / "logo.png").write_bytes(b"x")
    assert client.get(f"/data/{firma.slug}/branding/logo.png").status_code == 200


@pytest.mark.parametrize("slug", ["..", ".", "", "..\\..", "a/../..", "C:"])
def test_loeschen_bleibt_im_ordner(firma, slug):
    config.delete_company(slug)
    assert config.get_company(firma.slug) is not None


def test_loeschen_archiviert(firma):
    (firma.dir / "rechnung.pdf").write_bytes(b"x")
    config.delete_company(firma.slug)
    assert config.get_company(firma.slug) is None
    assert list((config.DATA_DIR / "geloeschte-firmen").glob(f"{firma.slug}-*/rechnung.pdf"))


def test_dateinamen(tmp_path):
    for boese in ("..\\..\\x", "../../x", "C:\\x", "/etc/x"):
        name = sicherer_dateiname(boese)
        assert not set(name) & set("/\\:") and not name.startswith(".")
    assert sicherer_dateiname("..") == "datei"
    assert sicherer_dateiname("RE-2027/001 a") == "RE-2027-001_a"
    (tmp_path / "R-1.xml").touch()
    assert freier_stamm(tmp_path, "R-1", (".pdf", ".xml")) == "R-1-2"
