#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lokale test van scrape_agenda.py met nagebootste KNSB-paginas (geen internet nodig)."""
import sys
from datetime import datetime
import scrape_agenda as s

MAANDPAGINA = """<html><body>
<nav><a href="/">Home</a> <a href="/marathon">Marathon</a> <a href="/marathon/agenda">Agenda</a></nav>
<h1>Agenda</h1>
<p>De agenda voor december 2026</p>
<div class="cal-nav">
<a href="https://www.knsbgroningen.nl/marathon/agenda/2026/11">&#8249; november 2026</a>
<a href="https://www.knsbgroningen.nl/marathon/agenda/2027/01">januari 2027 &#8250;</a>
</div>
<ul class="events">
<li><a href="/marathon/agenda/item/1490/2026-12-02-164500-training-langebaan-en-marathon">WO 2-12-2026 16:45 Training Langebaan en Marathon Sportcentrum Kardinge</a></li>
<li><a href="/marathon/agenda/item/1498/13-12-2026-oymk">ZO 13-12-2026 17:00 OYMK Sportcentrum Kardinge</a></li>
<li><a href="/marathon/agenda/item/1498/2026-12-13-170000-oymk">ZO 13-12-2026 17:00 OYMK Sportcentrum Kardinge</a></li>
<li><a href="/marathon/agenda/item/1560/2026-12-14-183000-training-langebaan-en-marathon">MA 14-12-2026 18:30 Training Langebaan en Marathon Sportcentrum Kardinge</a></li>
</ul>
<div class="jaarkiezer"><a href="/marathon/agenda/2021/10">oktober 2021</a></div>
</body></html>"""

MAANDPAGINA_JAN = """<html><body>
<h1>Agenda</h1>
<p>De agenda voor januari 2027</p>
<ul class="events">
<li><a href="/marathon/agenda/item/1601/2027-01-02-181500-nieuwjaarsmarathon">ZA 2-1-2027 18:15 Nieuwjaarsmarathon Sportcentrum Kardinge</a></li>
</ul>
</body></html>"""

def detail(naam, datum, aanvang, einde, omschrijving, inschrijven=None, competitie=False):
    """Detailpagina zoals de echte site, incl. verdwaald 'Locatie:'-label bovenaan."""
    if competitie:
        comp = "<p><strong>Competitie:</strong></p><p><em>Inschrijven NIET mogelijk.</em></p>"
    else:
        comp = ""
    if inschrijven == "ja":
        ins = "<p><em>Inschrijven mogelijk.</em></p><p><em>Losse inschrijving mogelijk.</em></p>"
    elif inschrijven == "nee" or competitie:
        ins = "<p><em>Losse inschrijving mogelijk.</em></p>"
    else:
        ins = ""
    return f"""<html><body>
<div class="zijkant"><p>Locatie:</p><p>Ereleden</p></div>
<nav><a href="/marathon/agenda">Agenda</a></nav>
<h1>Agenda</h1>
<h2>{naam}</h2>
<div class="detail">
<p><strong>Evenement:</strong></p><p>{naam}</p>
<p><strong>Datum:</strong></p><p>{datum}</p>
<p><strong>Aanvang:</strong></p><p>{aanvang}</p>
<p><strong>Einde:</strong></p><p>{einde}</p>
<p><strong>Locatie:</strong></p><p>Sportcentrum Kardinge</p>
<p><strong>Adres:</strong></p><p>Kardingerplein 1 Groningen</p>
<p><strong>Soort:</strong></p><p>{'Training' if 'Training' in naam else 'Wedstrijd'}</p>
{comp}
</div>
{ins}
<p>{omschrijving}</p>
<p>Terug naar het overzicht van december 2026</p>
<h3>Inschrijfformulier {naam}</h3>
</body></html>"""

OYMK_PAGINA = detail("OYMK", "13 december 2026", "17:00", "19:30",
                      "Het OYMK is voor licentiehouders en recreanten en ook niet YVG-leden "
                      "kunnen zich inschrijven. Er zijn geen kosten verbonden aan deze OYMK.",
                      inschrijven="ja")
TRAINING_14 = detail("Training Langebaan en Marathon", "14 december 2026", "18:30", "20:00",
                     "Training voor alle groepen.", competitie=True)

PAGINAS = {
    "https://www.knsbgroningen.nl/marathon/agenda": MAANDPAGINA,
    "https://www.knsbgroningen.nl/marathon/agenda/2027/01": MAANDPAGINA_JAN,
    "https://www.knsbgroningen.nl/marathon/agenda/item/1490/2026-12-02-164500-training-langebaan-en-marathon":
        detail("Training Langebaan en Marathon", "2 december 2026", "16:45", "18:00",
               "Training voor alle groepen.", competitie=True),
    "https://www.knsbgroningen.nl/marathon/agenda/item/1498/13-12-2026-oymk": OYMK_PAGINA,
    "https://www.knsbgroningen.nl/marathon/agenda/item/1498/2026-12-13-170000-oymk": OYMK_PAGINA,
    "https://www.knsbgroningen.nl/marathon/agenda/item/1560/2026-12-14-183000-training-langebaan-en-marathon": TRAINING_14,
    "https://www.knsbgroningen.nl/marathon/agenda/item/1601/2027-01-02-181500-nieuwjaarsmarathon":
        detail("Nieuwjaarsmarathon", "2 januari 2027", "18:15", "20:00",
               "Traditionele marathon op natuurijs of kunstijs.", inschrijven="ja"),
}

s.http_get = lambda url: PAGINAS[url]
s.REQUEST_DELAY = 0


# Vaste klok: de test draait altijd vanaf woensdag 10 december 2026,
# zodat de verwachtingen niet afhangen van de echte datum van vandaag.
class VasteKlok(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 12, 10, 12, 0, tzinfo=tz)


s.datetime = VasteKlok

events = s.schrap_agenda()
print("\n--- Gevonden evenementen ---")
for e in events:
    print(f"{e['start']:%a %d-%m-%Y %H:%M} | {e['naam']} | {e['locatie']} | {e['soort']}")

namen = [e["naam"] for e in events]

# 1. Ontdubbeld: OYMK staat 2x op de maandpagina maar 1x in de feed
assert len(namen) == len(set(namen)), "Dubbele evenementen in de feed!"
assert namen == ["OYMK", "Training Langebaan en Marathon", "Nieuwjaarsmarathon"], \
    f"Onverwachte evenementenlijst: {namen}"

# 2. Locatie uit het gegevensblok, niet het verdwaalde label
assert all(e["locatie"] == "Sportcentrum Kardinge" for e in events), \
    "Locatie komt niet uit het gegevensblok!"

# 3. RSS: aparte tags per kolom, geen inschrijfinfo
rss = s.bouw_rss(events)
import xml.etree.ElementTree as ET
ET.fromstring(rss)
assert '<knsb:dagdatum>zondag 13 december 2026</knsb:dagdatum>' in rss
assert '<knsb:tijdstip>17:00 - 19:30</knsb:tijdstip>' in rss
assert '<knsb:locatie>Sportcentrum Kardinge, Kardingerplein 1 Groningen</knsb:locatie>' in rss
assert "Inschrijven" not in rss.split("Inschrijfformulier")[0].split("<item>")[1], \
    "Inschrijfinfo moet uit de RSS-items blijven"
root = ET.fromstring(rss)
titels = [t.text for t in root.iter("title")][1:]
assert titels == ["OYMK", "Training Langebaan en Marathon", "Nieuwjaarsmarathon"], titels
items = list(root.iter("item"))
assert items[0].find("{*}dagdatum") is not None, "knsb:dagdatum tag ontbreekt"

desc = items[0].find("description").text
assert desc.startswith("Datum: zondag 13 december 2026"), desc
assert "Aanvang: 17:00 - Einde: 19:30" in desc
assert "Inschrijven" not in desc, "Geen inschrijfinfo in de beschrijving"

# 4. HTML: posteropzet met vast 1920x1080-canvas, achtergrond, logo's en 8 wedstrijden
html = s.bouw_html(events)
assert "achtergrond.jpg" in html, "Achtergrondafbeelding ontbreekt"
assert "logo-groningen.svg" in html, "Logo ontbreekt"
assert "Marathonagenda" in html, "Titel ontbreekt"
assert "refresh" in html, "Geen automatische verversing in de HTML"
assert "knsbgroningen.nl/marathon/agenda" in html or "Inschrijven op knsbgroningen.nl" in html, "Pill-verwijzing ontbreekt"
assert "logo-drenthe.svg" in html, "Drenthe-logo ontbreekt"
assert "Zien we jou op de baan?" in html, "Slogan ontbreekt"
assert "Inschrijven op knsbgroningen.nl" in html, "Inschrijfpill ontbreekt"
assert "width: 1920px" in html and "height: 1080px" in html, "Vast postercanvas ontbreekt"
assert "--schaal" in html and "innerWidth" in html, "Schaal-script ontbreekt"
assert "transform: scale(var(--schaal" in html, "Schaal-transformatie ontbreekt"
assert "<span class='dagdatum'>zondag 13 december 2026</span>" in html
assert "<span class='tijd'>17:00 - 19:30</span>" in html
assert "<span class='naam'>OYMK</span>" in html
assert "<span class='locatie'>Sportcentrum Kardinge</span>" in html
assert "Training" not in html, "Trainingen moeten uit de HTML blijven"
assert "Inschrijven mogelijk" not in html, "Geen inschrijfinfo in de HTML"
assert "Losse inschrijving" not in html, "Geen losse-inschrijfinfo in de HTML"
assert "Inschrijfformulier" not in html, "Geen inschrijfformulier in de HTML"
assert "{tijdstip}" not in html, "Sjabloonplaceholder niet gevuld"

# 5. Alleen de eerste MAX_WEDSTRIJDEN wedstrijden worden getoond
synth = []
for i in range(10):
    synth.append({
        "naam": f"Toernooi {i + 1}",
        "start": datetime(2027, 3, 1 + i, 14, 0),
        "eind": None,
        "locatie": "Testbaan",
        "adres": "Testweg 1",
        "soort": "Wedstrijd",
    })
html10 = s.bouw_html(synth)
antal = html10.count("class='wedstrijd'>")
assert antal == 8, f"verwacht 8 rijen, got {antal}"
assert "Toernooi 9" not in html10, "Meer dan 8 wedstrijden getoond"

# 6. Lege agenda: nette melding
html_leeg = s.bouw_html([])
assert "Momenteel geen wedstrijden gepland." in html_leeg
print("\nXML en HTML in orde. ALLE TESTEN GESLAAGD.")