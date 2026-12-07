"""Texte für den Postausgang. Jede Mail entsteht als Entwurf und wird erst
von Hand verschickt (Mailprogramm öffnet sich mit fertigem Text)."""
from datetime import date
from urllib.parse import quote

from .config import DIENSTLEISTER, MARKE
from .models import Nachricht, Rolle, Teilnehmer

GRUSS = f"\n\nIhr {MARKE}-Team\n{DIENSTLEISTER['firma']} · {DIENSTLEISTER['email']}"


def mailto(email: str, betreff: str, text: str) -> str:
    return f"mailto:{email}?subject={quote(betreff)}&body={quote(text)}"


def willkommen(t: Teilnehmer, kundenlink: str) -> Nachricht:
    if t.rolle == Rolle.ERZEUGER:
        mitte = ("wir suchen jetzt passende Abnehmer in Ihrer Nähe. Kennen Sie schon jemanden? "
                 "In Ihrem Bereich finden Sie einen Einladungslink zum Weitergeben.")
    else:
        mitte = ("wir suchen jetzt eine passende PV-Anlage in Ihrer Nähe und melden uns mit einem Vorschlag. "
                 "Haben Sie einen Nachbarn mit PV-Anlage im Blick? In Ihrem Bereich finden Sie einen "
                 "Einladungslink für ihn.")
    return Nachricht(teilnehmer_id=t.id, art="willkommen", betreff=f"{MARKE}: Ihre Anmeldung ist da",
                     text=f"Hallo {t.vorname},\n\ndanke für Ihre Anmeldung! {mitte}\n\n"
                          f"Ihr persönlicher Bereich, dort sehen Sie jederzeit den Stand:\n{kundenlink}{GRUSS}")


def unterschrift(t: Teilnehmer, gruppe_id: int, link: str, kundenlink: str) -> Nachricht:
    return Nachricht(teilnehmer_id=t.id, gruppe_id=gruppe_id, art="unterschrift",
                     betreff=f"{MARKE}: Ihr Partner ist gefunden, bitte unterschreiben",
                     text=f"Hallo {t.vorname},\n\nwir haben eine passende Gruppe für Sie gefunden. "
                          f"Bitte lesen und unterschreiben Sie Vertrag und Vollmacht online, das dauert "
                          f"etwa fünf Minuten:\n{link}\n\nDanach melden wir alles beim Netzbetreiber an. "
                          f"Sie bekommen dann eine Mail von Vorarlberg Netz und bestätigen einmal im "
                          f"Kundenportal.\n\nDen Stand sehen Sie jederzeit in Ihrem Bereich:\n{kundenlink}{GRUSS}")


def rechnung(t: Teilnehmer, gruppe_id: int, nummer: str, brutto: str, faellig: date, link: str) -> Nachricht:
    return Nachricht(teilnehmer_id=t.id, gruppe_id=gruppe_id, art="rechnung",
                     betreff=f"{MARKE}: Rechnung {nummer}",
                     text=f"Hallo {t.vorname},\n\nIhre Rechnung {nummer} über {brutto} € ist da, "
                          f"fällig bis {faellig:%d.%m.%Y}. Sie können sie hier ansehen, als PDF speichern "
                          f"und mit dem QR-Code in Ihrer Banking-App bezahlen:\n{link}{GRUSS}")


def preisaenderung(t: Teilnehmer, gruppe_id: int, alt: str, neu: str, ab: date, grund: str,
                   link: str) -> Nachricht:
    return Nachricht(teilnehmer_id=t.id, gruppe_id=gruppe_id, art="preisaenderung",
                     betreff=f"{MARKE}: Neuer Preis ab {ab:%d.%m.%Y}",
                     text=f"Hallo {t.vorname},\n\nder Preis für Ihren Nachbarstrom ändert sich ab "
                          f"{ab:%d.%m.%Y} von {alt} auf {neu} ct/kWh netto.\n\nGrund: {grund}\n\n"
                          f"Sind Sie nicht einverstanden, können Sie bis zu diesem Tag widersprechen "
                          f"oder den Vertrag kostenlos kündigen. Eine Antwort auf diese Mail genügt.\n\n"
                          f"Ihr Bereich: {link}{GRUSS}")


def zahlungserinnerung(t: Teilnehmer, gruppe_id: int, nummer: str, brutto: str, faellig: date,
                       link: str) -> Nachricht:
    return Nachricht(teilnehmer_id=t.id, gruppe_id=gruppe_id, art="zahlungserinnerung",
                     betreff=f"{MARKE}: Zahlungserinnerung zu Rechnung {nummer}",
                     text=f"Hallo {t.vorname},\n\nfür Ihre Rechnung {nummer} über {brutto} € (fällig am "
                          f"{faellig:%d.%m.%Y}) haben wir noch keinen Zahlungseingang gesehen. Vielleicht ist sie "
                          f"untergegangen. Hier können Sie sie ansehen und mit dem QR-Code bezahlen:\n{link}\n\n"
                          f"Haben Sie schon überwiesen? Dann ist diese Mail hinfällig.{GRUSS}")


def willkommen_gea(t: Teilnehmer, gruppe_id: int, name: str, kundenlink: str) -> Nachricht:
    return Nachricht(teilnehmer_id=t.id, gruppe_id=gruppe_id, art="willkommen",
                     betreff=f"{MARKE}: Ihre GEA „{name}“ ist eingerichtet",
                     text=f"Hallo {t.vorname or t.firma or ''},\n\nIhre gemeinschaftliche Erzeugungsanlage ist bei uns "
                          f"eingerichtet. In Ihrem Bereich laden Sie jeden Monat den Export aus dem EDA-Portal hoch "
                          f"und sehen sofort, wie viel Sonnenstrom jede Wohnung genutzt hat. Dort gibt es auch die "
                          f"Abrechnungsgrundlage als Excel.\n\nIhr Bereich (Link bitte aufheben):\n{kundenlink}{GRUSS}")


def gebuehr(t: Teilnehmer, gruppe_id: int, nummer: str, brutto: str, faellig: date, link: str,
            titel: str) -> Nachricht:
    return Nachricht(teilnehmer_id=t.id, gruppe_id=gruppe_id, art="gebuehr",
                     betreff=f"{MARKE}: Servicegebühr {nummer}",
                     text=f"Hallo {t.vorname or t.firma or ''},\n\nanbei unsere Rechnung {nummer} über {brutto} € für "
                          f"die Servicegebühr ({titel}), fällig bis {faellig:%d.%m.%Y}. Sie können sie hier ansehen "
                          f"und als PDF speichern:\n{link}{GRUSS}")


def einrichtung(t: Teilnehmer, gruppe_id: int, nummer: str, brutto: str, faellig: date, link: str) -> Nachricht:
    return Nachricht(teilnehmer_id=t.id, gruppe_id=gruppe_id, art="gebuehr",
                     betreff=f"{MARKE}: Rechnung {nummer} für die Einrichtung",
                     text=f"Hallo {t.vorname or t.firma or ''},\n\nanbei unsere einmalige Rechnung {nummer} über "
                          f"{brutto} € für die Einrichtung Ihres Nachbarstrom-Vertrags (Vermittlung, Vertrag und "
                          f"Anmeldung beim Netzbetreiber), fällig bis {faellig:%d.%m.%Y}. Sie können sie hier ansehen "
                          f"und als PDF speichern:\n{link}{GRUSS}")


def iban_geaendert(t: Teilnehmer, iban: str, kundenlink: str) -> Nachricht:
    """Bestätigung an den Kunden: wenn er die Änderung nicht selbst beantragt hat, merkt er es hier."""
    return Nachricht(teilnehmer_id=t.id, art="iban",
                     betreff=f"{MARKE}: Ihr Konto für die Zahlungen wurde geändert",
                     text=f"Hallo {t.vorname or t.firma or ''},\n\nIhr Konto für die Zahlungen wurde geändert. "
                          f"Ab sofort steht auf neuen Rechnungen die IBAN {iban}.\n\nHaben Sie diese Änderung nicht "
                          f"selbst beantragt? Dann melden Sie sich bitte sofort bei uns: {DIENSTLEISTER['email']}.\n\n"
                          f"Ihr Bereich: {kundenlink}{GRUSS}")


def neuer_link(t: Teilnehmer, kundenlink: str) -> Nachricht:
    return Nachricht(teilnehmer_id=t.id, art="link",
                     betreff=f"{MARKE}: Ihr neuer persönlicher Link",
                     text=f"Hallo {t.vorname or t.firma or ''},\n\nwir haben Ihnen einen neuen Link zu Ihrem "
                          f"persönlichen Bereich ausgestellt. Der bisherige Link gilt nicht mehr.\n\n{kundenlink}\n\n"
                          f"Bitte geben Sie den Link nicht weiter.{GRUSS}")


def storno(t: Teilnehmer, gruppe_id: int, nummer: str, original: str, link: str) -> Nachricht:
    return Nachricht(teilnehmer_id=t.id, gruppe_id=gruppe_id, art="storno",
                     betreff=f"{MARKE}: Storno zu Rechnung {original}",
                     text=f"Hallo {t.vorname or t.firma or ''},\n\nRechnung {original} ist mit der Stornorechnung "
                          f"{nummer} aufgehoben. Haben Sie schon bezahlt, verrechnen wir den Betrag mit der "
                          f"berichtigten Rechnung oder überweisen ihn zurück. Die Stornorechnung finden Sie hier:\n"
                          f"{link}{GRUSS}")
