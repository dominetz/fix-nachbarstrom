"""Rechnungen von FIX an den Erzeuger bzw. GEA-Betreiber.

Zwei Arten:
- Servicegebühr je geteilter kWh (GEA und P2P). Grundlage ist die geteilte Menge im Zeitraum,
  also die Summe der „Eigendeckung“ aller Abnehmer bzw. Wohnungen aus den EDA-Daten.
- Einrichtungsgebühr, einmal je P2P-Vertrag: FIX vermittelt, setzt den Vertrag auf und meldet
  beim Netzbetreiber an.

Bei einer P2P-Schenkung (Preis 0) verrechnet FIX nur die Einrichtung, die Servicegebühr nur mit
config.SCHENKUNG_SERVICEGEBUEHR.
"""
import json
from datetime import date

from sqlmodel import Session, select

from . import abrechnung, config, zahlung
from .models import Art, Gebuehr, Gruppe, GruppenStatus, Modell, Teilnehmer

# Ab hier ist der Vertrag unterschrieben und die Einrichtung kann verrechnet werden
EINRICHTUNG_AB = (GruppenStatus.UNTERSCHRIEBEN, GruppenStatus.REGISTRIERT, GruppenStatus.EDA_ANGEMELDET,
                  GruppenStatus.AKTIV, GruppenStatus.BEENDET)


def einmalig(g: Gruppe | None) -> bool:
    """P2P, bei dem der Erzeuger seinen Abnehmern selbst die Rechnung stellt. FIX liefert ihm die Zahlen
    und verrechnet Einrichtung und Servicegebühr. (Name aus der ersten Fassung, als es dort nur die
    Einrichtung gab.)"""
    return g is not None and g.art == Art.P2P and g.modell == Modell.SELBST


def schenkung(g: Gruppe, tag: date | None = None) -> bool:
    """P2P ohne Preis: der Strom ist geschenkt, es gibt keine Rechnungen an die Abnehmer."""
    return g.art == Art.P2P and abrechnung.preis_fuer(g, tag or date.today()) <= 0


def nur_gebuehr(g: Gruppe, tag: date | None = None) -> bool:
    """FIX stellt hier keine Rechnungen an Abnehmer oder Wohnungen, nur die eigene Servicegebühr."""
    return g.modell == Modell.SELBST or schenkung(g, tag)


def nummer(g: Gruppe, bis: date) -> str:
    return f"FIX-{g.id:04d}-{bis:%Y%m}"


def einrichtung_nummer(g: Gruppe) -> str:
    return f"FIX-{g.id:04d}-E"


def ueberschneidung(s: Session, g: Gruppe, von: date, bis: date) -> Gebuehr | None:
    """Servicegebühr an denselben Empfänger, deren Zeitraum sich mit von–bis überschneidet."""
    return s.exec(select(Gebuehr).where(Gebuehr.gruppe_id == g.id, Gebuehr.empfaenger_id == g.erzeuger_id,
                                        Gebuehr.art == "kwh", Gebuehr.von <= bis, Gebuehr.bis >= von,
                                        Gebuehr.storniert_am == None, Gebuehr.storno_zu_id == None)  # noqa: E711
                  .order_by(Gebuehr.von)).first()


def anlegen(s: Session, g: Gruppe, von: date, bis: date, kwh: float, datum: date | None = None) -> Gebuehr | None:
    """Gebührenrechnung für den Zeitraum. None, wenn keine Gebühr vereinbart ist, der Strom geschenkt ist
    oder der Zeitraum (auch nur teilweise) schon verrechnet ist."""
    if g.gebuehr_ct_kwh <= 0 or kwh <= 0 or (schenkung(g, von) and not config.SCHENKUNG_SERVICEGEBUEHR):
        return None
    if ueberschneidung(s, g, von, bis):
        return None
    n = abrechnung.freie_nummer(s, Gebuehr, nummer(g, bis))
    b = abrechnung.berechnen(kwh, g.gebuehr_ct_kwh, config.DIENSTLEISTER_UST)
    datum = datum or date.today()
    gebuehr = Gebuehr(nummer=n, gruppe_id=g.id, empfaenger_id=g.erzeuger_id, von=von, bis=bis, kwh=round(kwh, 3),
                      ct_kwh=g.gebuehr_ct_kwh, ust_satz=config.DIENSTLEISTER_UST, netto=b.netto, ust=b.ust,
                      brutto=b.brutto, datum=datum, faellig=abrechnung.faelligkeit(datum))
    s.add(gebuehr)
    s.flush()
    einfrieren(s, gebuehr)
    return gebuehr


def einrichtung(s: Session, g: Gruppe) -> Gebuehr | None:
    """Die gültige Einrichtungsrechnung der Gruppe, falls es sie schon gibt (ohne stornierte)."""
    return s.exec(select(Gebuehr).where(Gebuehr.gruppe_id == g.id, Gebuehr.art == "einrichtung",
                                        Gebuehr.storniert_am == None, Gebuehr.storno_zu_id == None)  # noqa: E711
                  ).first()


def einrichtung_anlegen(s: Session, g: Gruppe, datum: date | None = None) -> Gebuehr | None:
    """Einmalige Rechnung für das Aufsetzen des P2P-Vertrags. None, wenn kein Betrag festgelegt ist,
    der Vertrag noch nicht unterschrieben ist oder es die Rechnung schon gibt. Auch bei einer Schenkung."""
    if g.art != Art.P2P or g.einrichtung_eur <= 0 or g.status not in EINRICHTUNG_AB or einrichtung(s, g):
        return None
    datum = datum or date.today()
    netto = round(g.einrichtung_eur, 2)
    ust = round(netto * config.DIENSTLEISTER_UST, 2)
    gebuehr = Gebuehr(nummer=abrechnung.freie_nummer(s, Gebuehr, einrichtung_nummer(g)), art="einrichtung",
                      gruppe_id=g.id, empfaenger_id=g.erzeuger_id,
                      von=datum, bis=datum, kwh=0.0, ct_kwh=0.0, ust_satz=config.DIENSTLEISTER_UST, netto=netto,
                      ust=ust, brutto=round(netto + ust, 2), datum=datum, faellig=abrechnung.faelligkeit(datum))
    s.add(gebuehr)
    s.flush()
    einfrieren(s, gebuehr)
    return gebuehr


def snapshot(s: Session, x: Gebuehr) -> dict:
    """Inhalt der Rechnung von FIX, wie er beim Erstellen gilt."""
    g, e = s.get(Gruppe, x.gruppe_id), s.get(Teilnehmer, x.empfaenger_id)
    iban = config.DIENSTLEISTER.get("iban")
    gea = g.art == Art.GEA
    if x.art == "einrichtung":
        pos = {"text": "Einrichtung Peer-to-Peer-Vertrag: Vermittlung, Vertrag, Registrierung und Anmeldung beim "
                       "Netzbetreiber, pauschal", "menge": 1, "menge_text": "1", "preis": x.netto, "preis_einheit": "€"}
    else:
        pos = {"text": f"Servicegebühr {'Auswertung und Abwicklung' if gea else 'Vermittlung, Anmeldung und Abrechnung'}"
                       f", je geteilter kWh", "menge": x.kwh, "einheit": "kWh", "preis": x.ct_kwh,
               "preis_einheit": "ct/kWh"}
    pos["betrag"] = x.netto
    return {"aussteller": {k: config.DIENSTLEISTER.get(k, "") for k in ("firma", "adresse", "fn", "uid", "email")},
            "empfaenger": {"name": e.name, "strasse": e.strasse, "plz": e.plz, "ort": e.ort},
            "gruppe": {"art": g.art.value, "id": g.id, "titel": g.titel, "gemeinschafts_id": g.gemeinschafts_id},
            "iban": zahlung.iban_normalisieren(iban) if iban and zahlung.iban_gueltig(iban) else None,
            "positionen": [pos], "netto": x.netto, "ust_satz": x.ust_satz, "ust": x.ust, "brutto": x.brutto,
            "art": x.art}


def einfrieren(s: Session, x: Gebuehr) -> None:
    if not x.snapshot:
        x.snapshot = json.dumps(snapshot(s, x), ensure_ascii=False)
        s.add(x)


def stornieren(s: Session, x: Gebuehr, datum: date | None = None) -> Gebuehr:
    """Stornorechnung mit Bezug auf x (negative Beträge), x gilt danach als aufgehoben."""
    datum = datum or date.today()
    einfrieren(s, x)
    st = Gebuehr(nummer=abrechnung.freie_nummer(s, Gebuehr, f"{x.nummer}-S"), art=x.art, gruppe_id=x.gruppe_id,
                 empfaenger_id=x.empfaenger_id, von=x.von, bis=x.bis, kwh=-x.kwh, ct_kwh=x.ct_kwh,
                 ust_satz=x.ust_satz, netto=-x.netto, ust=-x.ust, brutto=-x.brutto, datum=datum, faellig=datum,
                 storno_zu_id=x.id, snapshot=abrechnung.storno_snapshot(x.snapshot, x.nummer, x.datum))
    x.storniert_am = datum
    s.add(x)
    s.add(st)
    s.flush()
    return st
