"""Artikelverwaltung und Positionen im Rechnungsformular."""

from decimal import Decimal

from app import config, service
from app.db import SessionLocal
from app.models import Article, Invoice
from test_empfaenger import POST, RECHNUNG, client  # noqa: F401 - Fixture

BERATUNG = {"name": "Beratung", "description": "Geleistete Stunden\r\nKostenstelle: 5262 0300\r\nArt: <1>",
            "unit": "HUR", "unit_price": "100.5", "tax_rate": "19"}


def artikel(slug):
    with SessionLocal() as s:
        return s.query(Article).filter(Article.company_slug == slug).order_by(Article.id).all()


def test_anlegen_bearbeiten_loeschen(client):
    assert client.post("/artikel/neu", data=BERATUNG).status_code == 303
    [a] = artikel(client.slug)
    assert (a.unit, a.unit_price, a.tax_rate) == ("HUR", Decimal("100.5"), 19)
    assert a.description == "Geleistete Stunden\nKostenstelle: 5262 0300\nArt: <1>"
    seite = client.get("/artikel").text
    assert "100,50 €" in seite and "Stunde" in seite and "<1>" not in seite
    assert "Beratung" in client.get("/neu").text
    assert "1 Artikel" in client.get("/einstellungen").text

    client.post(f"/artikel/{a.id}/bearbeiten", data={**BERATUNG, "name": "Neu", "description": ""})
    [a] = artikel(client.slug)
    assert (a.name, a.description) == ("Neu", "Neu")
    client.post(f"/artikel/{a.id}/löschen")
    assert artikel(client.slug) == []


def test_ungueltige_angaben(client):
    for falsch in ({"name": " "}, {"unit_price": "-1"}, {"unit_price": "abc"}, {"unit_price": "NaN"},
                   {"tax_rate": "25"}, {"unit": "XXX"}):
        assert client.post("/artikel/neu", data={**BERATUNG, **falsch}).status_code == 400
    assert artikel(client.slug) == []


def test_fremde_firma(client):
    client.post("/artikel/neu", data=BERATUNG)
    [a] = artikel(client.slug)
    andere = config.create_company({"display_name": "Andere"})
    client.cookies.set("active_company", andere.slug)
    assert client.get(f"/artikel/{a.id}/bearbeiten").status_code == 404
    assert client.post(f"/artikel/{a.id}/löschen").status_code == 404
    assert len(artikel(client.slug)) == 1


def test_positionen_mit_luecke_und_mehrzeilig(client):
    zweite = {"desc_3": "Fahrt", "qty_3": "1", "unit_3": "C62", "price_3": "50", "tax_3": "19"}
    r = client.post("/neu", data={**POST, **RECHNUNG, **zweite, "invoice_number": "A-1",
                                  "desc_1": BERATUNG["description"]})
    assert r.status_code == 303, r.text
    with SessionLocal() as s:
        inv = s.query(Invoice).filter(Invoice.company_slug == client.slug).one()
        assert [i.description.splitlines()[0] for i in inv.items] == ["Geleistete Stunden", "Fahrt"]
        assert inv.net_total == Decimal("8100.00")
        assert service.verify_chain(s, config.get_company(client.slug)) == []
        xml = (config.DATA_DIR / inv.xml_path).read_text(encoding="utf-8")
    assert ("<ram:Name>Geleistete Stunden</ram:Name>"
            "<ram:Description>Kostenstelle: 5262 0300\nArt: &lt;1&gt;</ram:Description>") in xml
