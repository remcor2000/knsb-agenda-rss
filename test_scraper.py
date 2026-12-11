#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lokale test van scrape_agenda.py met nagebootste KNSB-paginas (geen internet nodig)."""
import sys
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

def detail(naam, datum, aanvang, einde, locatie, adres, soort,
           omschrijving, inschrijven=False):
    ins = "<p><em>Inschrijven mogelijk.</em></p>" if inschrijven else ""
    return f"""<html><body>
<nav><a href="/marathon/agenda">Agenda</a></nav>
<h1>Agenda</h1>
<h2>{naam}</h2>
<div class="detail">
<p><strong>Evenement:</strong></p><p>{naam}</p>
<p><strong>Datum:</strong></p><p>{datum}</p>
<p><strong>Aanvang:</strong></p><p>{aanvang}</p>
<p><strong>Einde:</strong></p><p>{einde}</p>
<p><strong>Locatie:</strong></p><p>{locatie}</p>
<p><strong>Adres:</strong></p><p>{adres}</p>
<p><strong>Soort:</strong></p><p>{soort}</p>
</div>
{ins}
<p>{omschrijving}</p>
<p>Terug naar het overzicht van december 2026</p>
<h3>Inschrijfformulier {naam}</h3>
</body></html>"""

PAGINAS = {
    "https://www.knsbgroningen.nl/marathon/agenda": MAANDPAGINA,
    "https://www.knsbgroningen.nl/marathon/agenda/2027/01": MAANDPAGINA_JAN,
    "https://www.knsbgroningen.nl/marathon/agenda/item/1490/2026-12-02-164500-training-langebaan-en-marathon":
        detail("Training Langebaan en Marathon", "2 december 2026", "16:45", "18:00",
               "Sportcentrum Kardinge", "Kardingerplein 1 Groningen", "Training",
               "Training voor alle groepen."),
    "https://www.knsbgroningen.nl/marathon/agenda/item/1498/13-12-2026-oymk":
        detail("OYMK", "13 december 2026", "17:00", "19:30",
               "Sportcentrum Kardinge", "Kardingerplein 1 Groningen", "Wedstrijd",
               "Het OYMK is voor licentiehouders en recreanten en ook niet YVG-leden "
               "kunnen zich inschrijven. Er zijn geen kosten verbonden aan deze OYMK. "
               "De helmcap wordt in bruikleen verstrekt aan alle deelnemers van dit toernooi.",
               inschrijven=True),
    "https://www.knsbgroningen.nl/marathon/agenda/item/1560/2026-12-14-183000-training-langebaan-en-marathon":
        detail("Training Langebaan en Marathon", "14 december 2026", "18:30", "20:00",
               "Sportcentrum Kardinge", "Kardingerplein 1 Groningen", "Training",
               "Training voor alle groepen."),
    "https://www.knsbgroningen.nl/marathon/agenda/item/1601/2027-01-02-181500-nieuwjaarsmarathon":
        detail("Nieuwjaarsmarathon", "2 januari 2027", "18:15", "20:00",
               "Sportcentrum Kardinge", "Kardingerplein 1 Groningen", "Wedstrijd",
               "Traditionele marathon op natuurijs of kunstijs."),
}

s.http_get = lambda url: PAGINAS[url]
s.REQUEST_DELAY = 0

events = s.schrap_agenda()
print("\n--- Gevonden evenementen ---")
for e in events:
    print(f"{e['start']:%a %d-%m-%Y %H:%M} | {e['naam']} | {e['soort']} | "
          f"inschrijven={e['inschrijven']}")

namen = [e["naam"] for e in events]
assert "OYMK" in namen, "OYMK ontbreekt"
assert "Nieuwjaarsmarathon" in namen, "Nieuwjaarsmarathon (januari, via maandlink) ontbreekt"
assert events[0]["start"] <= events[-1]["start"], "Feed is niet oplopend gesorteerd"
assert len([n for n in namen if n == "Training Langebaan en Marathon"]) == 1, \
    "Meerdere trainingen verwacht"
assert any(e["omschrijving"] for e in events), "Omschrijving wordt niet meegenomen"

rss = s.bouw_rss(events)
import xml.etree.ElementTree as ET
ET.fromstring(rss)
print("XML is geldig. TEST GESLAAGD.")
