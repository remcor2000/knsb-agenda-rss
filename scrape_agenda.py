#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KNSB Gewest Groningen - Marathonagenda -> RSS + HTML voor Yodeck.

Haalt de agenda op van https://www.knsbgroningen.nl/marathon/agenda,
volgt de maandlinks voor de komende maanden, leest de detailpagina van
elk agendapunt en schrijft:

  * agenda.xml : RSS 2.0-feed, met per item aparte tags (knsb:dagdatum,
                 knsb:tijdstip, knsb:locatie) naast titel en beschrijving
  * agenda.html: tabelweergave met kolommen Dag + datum, Tijd, Evenement,
                 Locatie, voor de Yodeck "Webpage" app

Gebruik:  python3 scrape_agenda.py
Optioneel: python3 scrape_agenda.py pad/naar/map

Alleen Python-standaardbibliotheek; geen pip-installaties nodig.
"""

import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta
from email.utils import format_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

# ------------------------------------------------------------------ config

BASE_URL    = "https://www.knsbgroningen.nl"
AGENDA_URL  = BASE_URL + "/marathon/agenda"
OUTPUT_XML  = "agenda.xml"
OUTPUT_HTML = "agenda.html"
KNSB_NS     = "https://www.knsbgroningen.nl/marathon/agenda/ns"

MAANDEN_NL = ["januari", "februari", "maart", "april", "mei", "juni",
              "juli", "augustus", "september", "oktober", "november", "december"]
DAGEN_NL   = ["maandag", "dinsdag", "woensdag", "donderdag",
              "vrijdag", "zaterdag", "zondag"]

TZ = ZoneInfo("Europe/Amsterdam")
TIMEOUT       = 30     # seconden per HTTP-request
REQUEST_DELAY = 0.4    # beleefde pauze tussen requests
USER_AGENT    = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 "
                 "knsb-agenda-rss/1.2")

MAANDEN_VOORUIT = 2    # huidige maand + 2 maanden vooruit
MAX_ITEMS       = 30   # maximum aantal items in de feed
# "ascending" = eerstkomende evenement bovenaan (aanbevolen voor agenda's).
FEED_ORDER  = "ascending"
# None = alles; of "Wedstrijd" dan wel "Training" om te filteren op Soort.
ALLEEN_SOORT = None

# Labels op de detailpagina, in de volgorde waarin ze daar staan
LABEL_VOLGORDE = ["Evenement", "Datum", "Aanvang", "Einde", "Locatie",
                 "Adres", "Soort", "Competitie"]
ITEM_HREF_RE   = re.compile(r"/marathon/agenda/item/\d+")
MAAND_LINK_RE  = re.compile(
    r"^(?:[\u2039\u00ab<\u2013-\u2014\s]*)"
    r"(" + "|".join(MAANDEN_NL) + r")\s+(\d{4})"
    r"(?:\s*[\u203a\u00bb>].*)?$", re.IGNORECASE)

# ------------------------------------------------------------------ http

def http_get(url):
    """Haalt een pagina op en geeft de decodende tekst terug."""
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml",
        "Accept-Language": "nl-NL,nl;q=0.9,en;q=0.5",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = resp.read()
        ctype = resp.headers.get("Content-Type", "")
        m = re.search(r"charset=([\w-]+)", ctype)
        encoding = m.group(1) if m else "utf-8"
    return data.decode(encoding, errors="replace")

# ------------------------------------------------------------------ html-parsing

class PageParser(HTMLParser):
    """Verzamelt alle tekstregels en alle links (<a href> + tekst) van een pagina."""

    BLOCK_TAGS = {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6",
                  "table", "thead", "tbody", "ul", "ol", "section", "article",
                  "header", "footer", "nav", "main", "td", "th", "dd", "dt",
                  "label", "strong", "em", "span", "option", "form", "blockquote"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text_parts = []
        self.anchors = []
        self._href = None
        self._anchor_parts = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "a":
            href = next((v for k, v in attrs if k == "href"), None)
            self._href = href
            self._anchor_parts = []
        if tag == "br":
            self.text_parts.append("\n")
        if tag in self.BLOCK_TAGS:
            self.text_parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag == "a" and self._href is not None:
            text = " ".join("".join(self._anchor_parts).split())
            self.anchors.append((self._href, text))
            self._href = None
            self._anchor_parts = []
        if tag in self.BLOCK_TAGS:
            self.text_parts.append("\n")

    def handle_data(self, data):
        if self._skip_depth:
            return
        self.text_parts.append(data)
        if self._href is not None:
            self._anchor_parts.append(data)

    def lines(self):
        """Alle zichtbare tekst, opgesplitst in gestripte regels."""
        return [regel.strip() for regel in "".join(self.text_parts).split("\n")]


def parse_page(html_text):
    parser = PageParser()
    parser.feed(html_text)
    parser.close()
    return parser.lines(), parser.anchors

# ------------------------------------------------------------------ label-parsing

def label_naam(regel):
    """Geeft de labelnaam terug als de regel een bekend label is, anders None."""
    naam = regel.rstrip(":").strip()
    return naam if naam in LABEL_VOLGORDE else None


def parse_velden(lines):
    """Leest het gegevensblok van de detailpagina.

    Het blok wordt gezocht via het 'Evenement:'-label en daarna worden de
    labels in vaste volgorde afgelopen. Zo vangt de parser geen losse labels
    elders op de pagina (zoals een tweede 'Locatie:' in een menu of widget).
    Terug: (velden, index van de regel na het laatst geparsede label-waarde-paar).
    """
    velden = {}
    start = None
    for i, regel in enumerate(lines):
        if label_naam(regel) == "Evenement":
            start = i
            break

    if start is None:
        # Terugval: geen Evenement-label gevonden; eerste match per label.
        for i, regel in enumerate(lines):
            naam = label_naam(regel)
            if naam and naam not in velden:
                j = i + 1
                while j < len(lines) and not lines[j]:
                    j += 1
                if j < len(lines) and lines[j] and label_naam(lines[j]) is None:
                    velden[naam] = lines[j]
        return velden, None

    idx = start
    for label in LABEL_VOLGORDE:
        if label == "Evenement":
            pos = idx
        else:
            pos = None
            j = idx
            while j < min(idx + 15, len(lines)):
                if label_naam(lines[j]) == label:
                    pos = j
                    break
                j += 1
            if pos is None:
                continue
        # Waarde = eerstvolgende niet-lege regel die zelf geen label is
        k = pos + 1
        while k < len(lines) and not lines[k]:
            k += 1
        if k < len(lines) and lines[k] and label_naam(lines[k]) is None:
            velden[label] = lines[k]
            idx = k + 1
        else:
            idx = pos + 1
    return velden, idx


def parse_omschrijving(lines, start):
    """De vrije tekst na het gegevensblok, tot 'Terug naar het overzicht'."""
    if start is None:
        return ""
    stoppers = ("Terug naar het overzicht", "Inschrijfformulier",
                "Terug naar", "Aanmelden voor")
    stuk = []
    for regel in lines[start:]:
        if not regel or label_naam(regel):
            continue
        if any(regel.startswith(s) for s in stoppers):
            break
        if re.match(r"^(Inschrijven|Losse inschrijving)", regel, re.I):
            continue
        stuk.append(regel)
    tekst = re.sub(r"\s+", " ", " ".join(stuk)).strip()
    return tekst[:300].rstrip() + ("..." if len(tekst) > 300 else "")

# ------------------------------------------------------------------ helpers

def voeg_maanden_toe(jaar, maand, n):
    idx = (jaar * 12 + (maand - 1)) + n
    return idx // 12, idx % 12 + 1


def parse_datum_nl(tekst):
    """'13 december 2026' -> date, of None."""
    m = re.match(r"^(\d{1,2})\s+(" + "|".join(MAANDEN_NL) + r")\s+(\d{4})$",
                 tekst.strip(), re.IGNORECASE)
    if not m:
        return None
    try:
        from datetime import date
        return date(int(m.group(3)), MAANDEN_NL.index(m.group(2).lower()) + 1,
                    int(m.group(1)))
    except ValueError:
        return None


def parse_tijd(tekst):
    """'17:00' -> (uur, minuut) of None."""
    m = re.match(r"^(\d{1,2})[:.](\d{2})$", tekst.strip())
    if not m:
        return None
    uur, minuut = int(m.group(1)), int(m.group(2))
    if 0 <= uur <= 23 and 0 <= minuut <= 59:
        return uur, minuut
    return None


def item_id(url):
    """Het unieke agendapunt-nummer uit de URL (na /item/)."""
    m = re.search(r"/item/(\d+)/", url)
    return m.group(1) if m else url

# ------------------------------------------------------------------ scraping

def vind_item_links(anchors):
    links = {}
    for href, _tekst in anchors:
        if ITEM_HREF_RE.search(href or ""):
            links[urljoin(AGENDA_URL, href)] = None
    return list(links)


def vind_maand_links(anchors, van, tot):
    """Geeft agenda-URLs van maanden tussen 'van' en 'tot' (incl.) terug."""
    urls = {}
    for href, tekst in anchors:
        if not href or "/item/" in href or "agenda" not in href:
            continue
        m = MAAND_LINK_RE.match(tekst.strip())
        if not m:
            continue
        maand = MAANDEN_NL.index(m.group(1).lower()) + 1
        jaar = int(m.group(2))
        if (van[0], van[1]) <= (jaar, maand) <= (tot[0], tot[1]):
            urls[urljoin(AGENDA_URL, href)] = None
    return list(urls)


def haal_evenement_op(url):
    """Leest een agendapunt-detailpagina uit en geeft een event-dict terug."""
    lines, _anchors = parse_page(http_get(url))
    velden, vervolg = parse_velden(lines)

    naam = velden.get("Evenement", "").strip()
    datum = parse_datum_nl(velden.get("Datum", ""))
    aanvang = parse_tijd(velden.get("Aanvang", "") or "")
    einde = parse_tijd(velden.get("Einde", "") or "")

    if not naam or datum is None:
        return None

    if aanvang is None:
        aanvang = (0, 0)  # onbekende aanvangstijd -> 00:00

    start = datetime(datum.year, datum.month, datum.day,
                     aanvang[0], aanvang[1], tzinfo=TZ)
    if einde is not None:
        eind = datetime(datum.year, datum.month, datum.day,
                        einde[0], einde[1], tzinfo=TZ)
        if eind < start:            # loopt tot na middernacht
            eind += timedelta(days=1)
    else:
        eind = None

    return {
        "naam": naam,
        "start": start,
        "eind": eind,
        "locatie": velden.get("Locatie", "").strip(),
        "adres": velden.get("Adres", "").strip(),
        "soort": velden.get("Soort", "").strip(),
        "omschrijving": parse_omschrijving(lines, vervolg),
        "url": url,
    }


def schrap_agenda():
    """Hoofdflow: verzamel alle komende evenementen als event-dicts."""
    nu = datetime.now(TZ)
    van = (nu.year, nu.month)
    tot = voeg_maanden_toe(nu.year, nu.month, MAANDEN_VOORUIT)

    print(f"Ophalen: {AGENDA_URL}")
    lines, anchors = parse_page(http_get(AGENDA_URL))
    item_urls = vind_item_links(anchors)
    print(f"  {len(item_urls)} agendapunt-links gevonden op de huidige maandpagina")

    maand_urls = vind_maand_links(anchors, van, tot)
    for url in maand_urls:
        time.sleep(REQUEST_DELAY)
        print(f"Ophalen maandpagina: {url}")
        try:
            _l, a = parse_page(http_get(url))
            extra = vind_item_links(a)
            nieuw = [u for u in extra if u not in item_urls]
            item_urls.extend(nieuw)
            print(f"  +{len(nieuw)} agendapunt-links")
        except Exception as exc:
            print(f"  WAARSCHUWING: maandpagina mislukt ({exc}); verder gegaan")

    # De site linkt elk agendapunt soms op twee manieren (twee URL-varianten);
    # ontdubbelen op agendapunt-nummer.
    gezien, uniek = set(), []
    for u in item_urls:
        k = item_id(u)
        if k not in gezien:
            gezien.add(k)
            uniek.append(u)
    print(f"  {len(uniek)} unieke agendapunten na ontdubbelen")

    evenementen = []
    for url in uniek:
        time.sleep(REQUEST_DELAY)
        try:
            ev = haal_evenement_op(url)
            if ev:
                evenementen.append(ev)
        except Exception as exc:
            print(f"WAARSCHUWING: {url} mislukt ({exc})")

    # Filter: alleen vanaf vandaag, optioneel op Soort
    vandaag = nu.date()
    komende = [e for e in evenementen if e["start"].date() >= vandaag]
    if ALLEEN_SOORT:
        komende = [e for e in komende
                   if e["soort"].lower() == ALLEEN_SOORT.lower()]
    komende.sort(key=lambda e: e["start"])
    komende = komende[:MAX_ITEMS]
    print(f"{len(komende)} komende evenementen voor de feed "
          f"(van {len(evenementen)} geparseerd)")
    return komende

# ------------------------------------------------------------------ opmaak-hulpjes

def esc(tekst):
    from xml.sax.saxutils import escape
    return escape(tekst or "")


def dag_datum(ev):
    """'zondag 13 december 2026'"""
    dag = DAGEN_NL[ev["start"].weekday()]
    return f"{dag} {ev['start'].day} {MAANDEN_NL[ev['start'].month - 1]} {ev['start'].year}"


def tijdstip(ev):
    """'17:00 - 19:30' (of alleen de aanvang)"""
    if ev["eind"]:
        return f"{ev['start']:%H:%M} - {ev['eind']:%H:%M}"
    return f"{ev['start']:%H:%M}"


def locatie_tekst(ev):
    return ", ".join(x for x in (ev["locatie"], ev["adres"]) if x)

# ------------------------------------------------------------------ RSS

def item_beschrijving(ev):
    regels = [f"Datum: {dag_datum(ev)}"]
    if ev["eind"]:
        regels.append(f"Aanvang: {ev['start']:%H:%M} - Einde: {ev['eind']:%H:%M}")
    else:
        regels.append(f"Aanvang: {ev['start']:%H:%M}")
    if locatie_tekst(ev):
        regels.append(f"Locatie: {locatie_tekst(ev)}")
    if ev["soort"]:
        regels.append(f"Soort: {ev['soort']}")
    if ev["omschrijving"]:
        regels.append("")
        regels.append(ev["omschrijving"])
    return "\n".join(regels)


def bouw_rss(evenementen):
    nu = datetime.now(TZ)
    if FEED_ORDER == "descending":
        evenementen = list(reversed(evenementen))

    items = []
    for ev in evenementen:
        items.append(
            "    <item>\n"
            f"      <title>{esc(ev['naam'])}</title>\n"
            f"      <link>{esc(ev['url'])}</link>\n"
            f"      <description>{esc(item_beschrijving(ev))}</description>\n"
            f"      <guid isPermaLink=\"true\">{esc(ev['url'])}</guid>\n"
            f"      <pubDate>{format_datetime(ev['start'])}</pubDate>\n"
            f"      <knsb:dagdatum>{esc(dag_datum(ev))}</knsb:dagdatum>\n"
            f"      <knsb:tijdstip>{esc(tijdstip(ev))}</knsb:tijdstip>\n"
            f"      <knsb:locatie>{esc(locatie_tekst(ev))}</knsb:locatie>\n"
            f"      <knsb:soort>{esc(ev['soort'])}</knsb:soort>\n"
            "    </item>"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom" '
        f'xmlns:knsb="{KNSB_NS}">\n'
        "  <channel>\n"
        "    <title>Marathonagenda KNSB Gewest Groningen</title>\n"
        f"    <link>{esc(AGENDA_URL)}</link>\n"
        "    <description>Aankomende marathonevenementen en trainingen van "
        "KNSB Gewest Groningen in Sportcentrum Kardinge.</description>\n"
        "    <language>nl-nl</language>\n"
        f"    <lastBuildDate>{format_datetime(nu)}</lastBuildDate>\n"
        "    <ttl>720</ttl>\n"
        "    <generator>knsb-agenda-rss</generator>\n"
        f"    <atom:link href=\"{esc(AGENDA_URL)}\" rel=\"self\"/>\n"
        + "\n".join(items) + "\n"
        "  </channel>\n"
        "</rss>\n"
    )

# ------------------------------------------------------------------ HTML

HTML_SJABLOON_KOP = """<!DOCTYPE html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="3600">
<title>Marathonagenda KNSB Gewest Groningen</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", Arial, Helvetica, sans-serif;
    margin: 0; padding: 2rem;
    background: #0d1b2a; color: #eef2f7;
  }}
  h1 {{ font-size: 2.2rem; margin: 0 0 .3rem; }}
  .sub {{ color: #9fb3c8; font-size: 1.1rem; margin: 0 0 1.5rem; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 1.35rem; }}
  th {{
    text-align: left; padding: .6rem .9rem;
    background: #1b4965; color: #fff; letter-spacing: .04em;
  }}
  th.tijd, th.tijd-kolom {{ width: 16%; }}
  td {{ padding: .55rem .9rem; border-bottom: 1px solid #22384d; }}
  tbody tr:nth-child(even) {{ background: #13293d; }}
  td.datum, td.tijd {{ white-space: nowrap; }}
  td.titel {{ font-weight: 600; }}
  td.locatie {{ color: #b8c9da; }}
  .leeg {{ padding: 2rem; font-size: 1.3rem; color: #9fb3c8; }}
  .voetnoot {{ margin-top: 1.5rem; color: #7f95a9; font-size: .9rem; }}
</style>
</head>
<body>
<h1>Marathonagenda KNSB Gewest Groningen</h1>
<p class="sub">Aankomende trainingen en wedstrijden &middot; Sportcentrum Kardinge</p>
<table>
  <thead>
    <tr><th>Dag + datum</th><th class="tijd-kolom">Tijd</th><th>Evenement</th><th>Locatie</th></tr>
  </thead>
  <tbody>
"""

HTML_SJABLOON_VOET = """  </tbody>
</table>
<p class="voetnoot">Laatst bijgewerkt: {tijdstip} &middot; bron: knsbgroningen.nl</p>
</body>
</html>
"""


def bouw_html(evenementen):
    """Tabelweergave met kolommen: Dag + datum, Tijd, Evenement, Locatie."""
    nu = datetime.now(TZ)
    rijen = []
    for ev in evenementen:
        rijen.append(
            "    <tr>\n"
            f"      <td class='datum'>{esc(dag_datum(ev))}</td>\n"
            f"      <td class='tijd'>{esc(tijdstip(ev))}</td>\n"
            f"      <td class='titel'>{esc(ev['naam'])}</td>\n"
            f"      <td class='locatie'>{esc(locatie_tekst(ev))}</td>\n"
            "    </tr>"
        )
    if not rijen:
        rijen = ["    <tr><td colspan='4' class='leeg'>"
                 "Momenteel geen agendapunten gepland.</td></tr>"]
    return (
        HTML_SJABLOON_KOP
        + "\n".join(rijen) + "\n"
        + HTML_SJABLOON_VOET.format(tijdstip=f"{nu:%d-%m-%Y %H:%M}")
    )

# ------------------------------------------------------------------ main

def main():
    basis = sys.argv[1] if len(sys.argv) > 1 else ""
    xml_pad = os.path.join(basis, OUTPUT_XML) if basis else OUTPUT_XML
    html_pad = os.path.join(basis, OUTPUT_HTML) if basis else OUTPUT_HTML

    evenementen = schrap_agenda()

    if not evenementen and (os.path.exists(xml_pad) or os.path.exists(html_pad)):
        print("Geen evenementen gevonden; bestaande bestanden niet overschreven.")
        return 1
    if not evenementen:
        print("WAARSCHUWING: geen evenementen gevonden; lege uitvoer geschreven.")

    with open(xml_pad, "w", encoding="utf-8") as fh:
        fh.write(bouw_rss(evenementen))
    print(f"RSS geschreven naar {xml_pad} ({len(evenementen)} items)")
    with open(html_pad, "w", encoding="utf-8") as fh:
        fh.write(bouw_html(evenementen))
    print(f"HTML geschreven naar {html_pad}")
    return 0


if __name__ == "__main__":
    sys.exit(main())