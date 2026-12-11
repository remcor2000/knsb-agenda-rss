# KNSB Marathonagenda → RSS voor Yodeck

Haalt dagelijks automatisch de marathonagenda van
[knsbgroningen.nl/marathon/agenda](https://www.knsbgroningen.nl/marathon/agenda)
op en publiceert die als RSS-feed die je in Yodeck kunt tonen met de
**Custom RSS** app.

## Hoe werkt het?

- `scrape_agenda.py` leest de agendapagina (huidige maand + 2 maanden vooruit),
  volgt elk agendapunt naar de detailpagina en leest daar: evenement, datum,
  aanvang, einde, locatie, adres, soort (wedstrijd/training) en of inschrijven
  mogelijk is.
- Alleen evenementen van vandaag en later komen in de feed, gesorteerd op
  datum/tijd (eerstkomende bovenaan).
- De GitHub Actions workflow (`.github/workflows/update-feed.yml`) draait dit
  elke nacht om 05:00 Nederlandse tijd, commit de nieuwe `agenda.xml` en
  publiceert die automatisch via GitHub Pages naar een publieke URL.
- Het script gebruikt alleen de Python-standaardbibliotheek: geen
  `requirements.txt`, geen pip-installaties.

## Stap 1: Eerste run (handmatig starten)

1. Ga in de repository naar het tabblad **Actions**.
2. Kies links de workflow **"RSS-feed bijwerken"** en klik **Run workflow**.
3. De workflow maakt `agenda.xml`, activeert automatisch GitHub Pages en
   publiceert de feed. Daarna is de feed bereikbaar op:

   ```
   https://remcor2000.github.io/knsb-agenda-rss/agenda.xml
   ```

4. Ziet de run een foutmelding over Pages? Ga dan eenmalig naar
   **Settings → Pages** en zet de bron op **GitHub Actions**, en start de
   workflow opnieuw.

Ook zonder handmatige start draait de workflow elke nacht om 05:00
Nederlandse tijd automatisch.

## Stap 2: Yodeck instellen

1. Log in op [Yodeck](https://www.yodeck.com) en ga naar **Apps**.
2. Voeg de app **Custom RSS** toe.
3. Plak de feed-URL uit stap 1.
4. Stel in hoeveel posts je wilt tonen (bijvoorbeeld 5-10) en hoe lang elke
   post blijft staan (minimaal 5 seconden).
5. Zet het verversingsinterval op bijv. 60 minuten (de feed zelf verandert
   maar 1x per dag).
6. Zet eventueel een standaardafbeelding (bijv. een foto van de ijsbaan),
   want de agenda zelf heeft geen afbeeldingen.
7. Sla op en voeg de app toe aan je playlist/monitor.

Tip: Yodeck toont zelf géén datum bij een feed-item; het script zet daarom
datum en tijd in de titel van elk item, zodat het scherm altijd duidelijk
blijft.

## Instellingen aanpassen

Bovenaan in `scrape_agenda.py`:

| Instelling | Standaard | Betekenis |
| --- | --- | --- |
| `MAANDEN_VOORUIT` | 2 | Hoeveel maanden vooruit de agenda wordt gelezen |
| `MAX_ITEMS` | 30 | Maximum aantal items in de feed |
| `ALLEEN_SOORT` | `None` | Bijv. `"Wedstrijd"` om alleen wedstrijden te tonen |
| `FEED_ORDER` | `"ascending"` | Zet op `"descending"` als Yodeck de feed op zijn kop toont |
| `OUTPUT_FILE` | `agenda.xml` | Naam van het feedbestand |

Na een wijziging even de workflow handmatig starten (Stap 1) zodat de feed
meteen ververst.

## Problemen oplossen

- **Feed-URL doet niets in Yodeck**: open de URL eerst in je browser. Zie je
  XML? Dan werkt de feed; check dan de instellingen van de Custom RSS app.
- **Workflow faalt**: klik in Actions op de mislukte run en bekijk de log. Meest
  vastgestelde oorzaak: de website van KNSB Groningen heeft een andere
  structuur gekregen. Het script print duidelijk welke stap faalt.
- **Lege feed in de zomerstop**: als er geen evenementen gepland staan, schrijft
  het script een lege (maar geldige) feed.
- **Tijd van de run aanpassen**: verander de `cron`-regel in
  `.github/workflows/update-feed.yml` (`0 4 * * *` = 04:00 UTC).

## Alternatief zonder GitHub

Heb je eigen webhosting? Draai het script dan zelf (Windows Taakplanner of
Linux cron) en upload `agenda.xml` naar je webserver:

```
python3 scrape_agenda.py /pad/naar/upload/agenda.xml
```

Yodeck heeft de feed via een gewone URL nodig; een bestand dat alleen op je
eigen pc staat, kan Yodeck niet bereiken.
