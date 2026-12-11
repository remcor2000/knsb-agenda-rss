#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
KNSB Gewest Groningen - Marathonagenda -> RSS-feed voor Yodeck.

Haalt de agenda op van https://www.knsbgroningen.nl/marathon/agenda,
volgt de maandlinks voor de komende maanden, leest de detailpagina van
elk agendapunt en schrijft een RSS 2.0-feed (agenda.xml) die je kunt
gebruiken in de Yodeck "Custom RSS" app.

Gebruik:  python3 scrape_agenda.py
Optioneel: python3 scrape_agenda.py pad/naar/uitvoer.xml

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
OUTPUT_FILE = "agenda.xml"

MAANDEN_NL = ["januari", "februari", "maart", "april", "mei", "juni",
              "juli", "augustus", "september", "oktober", "november", "december"]
DAGEN_NL   = ["maandag", "dinsdag", "woensdag", "donderdag",
              "vrijdag", "zaterdag", "zondag"]

TZ = ZoneInfo("Europe/Amsterdam")
TIMEOUT       = 30     # seconden per HTTP-request
REQUEST_DELAY = 0.4    # beleefde pauze tussen requests
USER_AGENT    = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 "
                 "knsb-agenda-rss/1.1")

MAANDEN_VOORUIT = 2    # huidige maand + 2 maanden vooruit
MAX_ITEMS       = 30   # maximum aantal items in de feed
# "ascending" = eerstkomende evenement bovenaan (aanbevolen voor agenda's).
# Zet op "descending" als Yodeck de feed op zijn kop toont.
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


def inschrijf_regels(lines):
    """Inschrijfinformatie van de pagina als leesbare regels."""
    regels = []
    if any(re.match(r"^(Losse )?[Ii]nschrijven mogelijk", l) for l in lines):
        regels.append("Inschrijven mogelijk.")
    elif any(re.match(r"^[Ii]nschrijven NIET mogelijk", l) for l in lines):
        regels.append("Inschrijven (nog) niet mogelijk.")
    if any(re.match(r"^[Ll]osse inschrijving mogelijk", l) for l in lines):
        regels.append("Losse inschrijving mogelijk.")
    return regels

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
        "inschrijving": inschrijf_regels(lines),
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

# ------------------------------------------------------------------ RSS

def esc(tekst):
    from xml.sax.saxutils import escape
    return escape(tekst or "")


def item_titel(ev):
    dag = DAGEN_NL[ev["start"].weekday()]
    return (f"{ev['naam']} - {dag} {ev['start'].day} "
            f"{MAANDEN_NL[ev['start'].month - 1]} {ev['start'].year}, "
            f"{ev['start']:%H:%M}")


def item_beschrijving(ev):
    regels = [f"Datum: {DAGEN_NL[ev['start'].weekday()]} {ev['start'].day} "
              f"{MAANDEN_NL[ev['start'].month - 1]} {ev['start'].year}"]
    if ev["eind"]:
        regels.append(f"Aanvang: {ev['start']:%H:%M} - Einde: {ev['eind']:%H:%M}")
    else:
        regels.append(f"Aanvang: {ev['start']:%H:%M}")
    locatie = ", ".join(x for x in (ev["locatie"], ev["adres"]) if x)
    if locatie:
        regels.append(f"Locatie: {locatie}")
    if ev["soort"]:
        regels.append(f"Soort: {ev['soort']}")
    regels.extend(ev["inschrijving"])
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
            f"      <title>{esc(item_titel(ev))}</title>\n"
            f"      <link>{esc(ev['url'])}</link>\n"
            f"      <description>{esc(item_beschrijving(ev))}</description>\n"
            f"      <guid isPermaLink=\"true\">{esc(ev['url'])}</guid>\n"
            f"      <pubDate>{format_datetime(ev['start'])}</pubDate>\n"
            "    </item>"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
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

# ------------------------------------------------------------------ main

def main():
    uitvoer = sys.argv[1] if len(sys.argv) > 1 else OUTPUT_FILE
    evenementen = schrap_agenda()

    if not evenementen and os.path.exists(uitvoer):
        print("Geen evenementen gevonden; bestaande feed niet overschreven.")
        return 1
    if not evenementen:
        print("WAARSCHUWING: geen evenementen gevonden; lege feed geschreven.")

    rss = bouw_rss(evenementen)
    with open(uitvoer, "w", encoding="utf-8") as fh:
        fh.write(rss)
    print(f"Feed geschreven naar {uitvoer} ({len(evenementen)} items)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
