# spraak-naar-tekst

## Doel

`spraaktekst` zet audio-opnames om in tekst, volledig lokaal. Het programma bewaakt een map. Elke nieuwe opname (mp3, wav, flac of ogg) krijgt een tekstbestand met dezelfde naam in een tweede map:

```
D:\opnames\20261123_150005_kanaal1.wav
D:\teksten\20261123_150005_kanaal1.txt
```

Dit is het spraak-naar-tekstdeel van voicerec (de dienst `voicerec-tekst` op de ALECS-servers), losgemaakt van de opnamedienst. Het draait op Windows en Linux.

- Herkenner: [whisper.cpp](https://github.com/ggml-org/whisper.cpp) 1.8.3, Nederlands en Engels. De taal wordt per opname bepaald.
- Woorden waarover whisper twijfelt (zekerheid onder `woord_drempel`) worden `...`. Een opname zonder herkenbare spraak geeft een bestand met alleen `...`.
- Spraakdetectie vooraf (Silero VAD): opnames zonder spraak worden niet door whisper gehaald. Daardoor verzint whisper geen tekst bij ruis of tonen.
- Er is geen internet nodig na de installatie. De Linux-dienst heeft zelfs geen netwerktoegang.

## Vereisten

- Windows 10/11 (x64) of Linux met systemd (bijv. Ubuntu 24.04/26.04)
- Windows: geen Python vooraf; `setup.ps1` zet een eigen Python (3.14.10) in de map. Linux: Python 3.8 of nieuwer. Alleen de standaardbibliotheek, geen `pip install`.
- Windows: de **Microsoft Visual C++ Redistributable (x64)**, die whisper.cpp nodig heeft. Staat op de meeste pc's al, want veel programma's installeren hem. `setup.ps1` controleert dit en meldt het als hij ontbreekt. Installeren vraagt beheerdersrechten:

  ```powershell
  winget install -e --id Microsoft.VCRedist.2015+.x64
  ```
- Schijfruimte: ca. 770 MB voor beide modellen (190 MB met alleen `small`)
- Geheugen: ca. 1 GB vrij met het turbo-model, ca. 500 MB met `small`
- Een x64-CPU met AVX2 (Windows-build en Linux-pakket); op ARM getest met een Raspberry Pi 5 (via voicerec)
- Internet tijdens de installatie, of de bestanden vooraf meegeven (zie hieronder)

## Installatie

### Windows

1. Kopieer of clone deze map naar de pc, bijv. `C:\spraaktekst`. Python hoeft niet geïnstalleerd te zijn.
2. Voer in die map uit:

   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Invoermap D:\opnames -Uitvoermap D:\teksten
   ```

`setup.ps1` doet het volgende, alles binnen deze map:
- downloadt het officiële ingebouwde Python-pakket 3.14.10 van python.org (13 MB, sha256 gecontroleerd) naar `python\`. Dit is een losse Python die niets in Windows registreert en alleen voor deze map werkt. Weggooien van de map is genoeg om het te verwijderen;
- downloadt `whisper-bin-x64.zip` van de GitHub-release van whisper.cpp 1.8.3, controleert de sha256 en neemt alleen de benodigde bestanden over naar `whisper\`;
- downloadt de modellen naar `modellen\` (vaste versie, sha256 gecontroleerd);
- maakt `spraaktekst.ini` en controleert de instellingen.

| Parameter | Betekenis |
|---|---|
| `-Invoermap`, `-Uitvoermap` | De mappen; mogen ook later in `spraaktekst.ini` |
| `-Modellen beide\|turbo\|small` | `beide` (standaard): turbo voor nauwkeurigheid, small bij een volle wachtrij. `small`: alleen het snelle model (190 MB in plaats van 764 MB) |
| `-ModellenVan <map>` | Modellen uit een map halen in plaats van downloaden (pc zonder internet) |
| `-WhisperZip <pad>` | Een al gedownloade `whisper-bin-x64.zip` gebruiken |
| `-PythonZip <pad>` | Een al gedownloade `python-3.14.10-embed-amd64.zip` gebruiken |
| `-SysteemPython` | Een al geïnstalleerde Python (3.8 of nieuwer) gebruiken in plaats van de ingebouwde |
| `-Taak` | Geplande taak maken die spraaktekst bij aanmelden zonder venster start (log in `log\spraaktekst.log`) |
| `-VerwijderTaak` | Die taak weer verwijderen |

Opnieuw uitvoeren kan altijd: wat er al is, wordt overgeslagen. Een bestaande `spraaktekst.ini` blijft staan.

**Pc zonder internet:** voer `setup.ps1` eerst uit op een pc met internet en kopieer daarna de hele map, inclusief `python\`, `whisper\` en `modellen\`. Of geef de bestanden mee met `-PythonZip`, `-WhisperZip` en `-ModellenVan`.

`start.cmd` gebruikt de Python in `python\` als die er is, anders `py` of `python` van de pc.

### Linux

```
git clone <deze repository> && cd spraak-naar-tekst
sudo bash install.sh --invoermap /data/opnames --uitvoermap /data/teksten
```

- whisper.cpp komt uit de pakketbron (Ubuntu 26.04: pakket `whisper.cpp`). Ontbreekt het pakket (zoals bij 24.04), dan bouwt het script versie 1.8.3 uit de broncode (sha256 gecontroleerd; installeert zo nodig `g++`, `cmake` en `make`).
- Het programma komt in `/opt/spraaktekst`, de modellen in `/opt/spraaktekst/modellen` en de instellingen in `/etc/spraaktekst/spraaktekst.ini`.
- De dienst `spraaktekst` draait als de gebruiker die `sudo` aanroept (anders `--gebruiker <naam>`). Die gebruiker moet de invoermap kunnen lezen en in de uitvoermap kunnen schrijven.
- Overige opties: `--modellen beide|turbo|small` en `--modellen-van <map>` (server zonder internet).

Beheer:

```
sudo bash install.sh status
sudo bash install.sh verwijder            # modellen, whisper en instellingen blijven staan
sudo bash install.sh verwijder --alles    # ook die weg; teksten blijven altijd staan
journalctl -u spraaktekst -f
```

## Gebruik

Windows, in de installatiemap:

```powershell
.\start.cmd
```

Het programma blijft draaien en verwerkt elke nieuwe opname. Stoppen met Ctrl+C. Een opname die op dat moment wordt herkend, komt bij de volgende start opnieuw aan de beurt.

Andere mogelijkheden (ook op Linux: `python3 -m spraaktekst ...` vanuit de programmamap):

```powershell
.\start.cmd --eenmalig
```

```powershell
.\start.cmd --eenmalig --invoermap D:\andere\opnames --uitvoermap D:\andere\teksten
```

```powershell
.\start.cmd --controleer
```

- `--eenmalig` verwerkt wat er nu staat en stopt daarna. De afsluitcode is 1 als er opnames mislukt zijn.
- `--invoermap` en `--uitvoermap` gaan voor de ini.
- `--controleer` controleert alleen de instellingen.

Een opname wordt al verwerkt als er een tekst met dezelfde naam is, of als ze in de lijst `.spraaktekst-verwerkt.lijst` (in de uitvoermap) staat. Wil je een opname opnieuw laten omzetten, verwijder dan de tekst en haal de naam uit die lijst.

## Instellingen (`spraaktekst.ini`)

Elke instelling staat met uitleg in `spraaktekst.voorbeeld.ini`. Relatieve paden gelden vanaf de map van het ini-bestand.

| Sectie | Instelling | Standaard | Betekenis |
|---|---|---|---|
| mappen | `invoermap` | – | Map met opnames (alleen die map zelf, geen submappen) |
| mappen | `uitvoermap` | – | Map voor de teksten; moet een andere map zijn |
| mappen | `extensies` | `mp3, wav, flac, ogg` | Welke bestanden worden omgezet |
| mappen | `wacht_s` | 5 | Een opname moet zo lang ongewijzigd zijn (nog bezig met kopiëren of opnemen) |
| mappen | `max_map_mb` | 0 | Limiet voor alle `.txt` samen; oudste eerst weg. 0 = geen limiet |
| mappen | `statusbestand` | in de uitvoermap | Lijst met verwerkte opnames |
| herkenning | `whisper` | automatisch | Pad naar `whisper-cli` |
| herkenning | `model` | turbo | Nauwkeurig model |
| herkenning | `snel_model` | small | Voor de taalbepaling, en als er meer dan `wachtrij_snel` opnames wachten. Leeg = gelijk aan `model` |
| herkenning | `wachtrij_snel` | 10 | Zie `snel_model` |
| herkenning | `talen` | `nl, en` | Talen die voorkomen |
| herkenning | `woord_drempel` | 0.40 | Zekerheid waaronder een woord `...` wordt |
| herkenning | `threads` | 4 | CPU-cores voor het herkennen |
| herkenning | `vad_model` | Silero | Spraakdetectie vooraf. Leeg = uit |
| herkenning | `vad_drempel` | 0.2 | Lager = minder snel afkeuren |
| herkenning | `lage_prioriteit` | ja | Herkennen gebruikt alleen rekentijd die over is (Windows: whisper op prioriteit Laag; Linux: nice 19) |
| algemeen | `logbestand` | leeg | Log ook naar dit bestand (1 MB, 3 oude bewaard) |

## Werking

1. Elke 2 seconden kijkt het programma in de invoermap. Daar zoekt het bestanden met een ingestelde extensie die nog niet verwerkt zijn en al `wacht_s` niet veranderd zijn. De oudste komt eerst.
2. `whisper-vad-speech-segments` controleert of er spraak in zit. Zo niet, dan wordt de tekst `...`.
3. Met `small` bepaalt whisper de taal. Valt die buiten `talen`, dan wordt de opname in elke toegestane taal omgezet en telt de uitkomst met de hoogste gemiddelde zekerheid.
4. `whisper-cli` zet de opname om. Het gebruikt daarbij `-nf` (geen terugval op hogere temperatuur, anders klopt de zekerheid per woord niet), `-mc 0` (een fout plant zich niet voort) en JSON-uitvoer met de zekerheid per token.
5. Tokens worden weer woorden. Woorden onder de drempel, geluidsaanduidingen (`[Muziek]`) en herhalingslussen worden `...`.
6. De tekst wordt eerst als `.txt.part` geschreven en daarna hernoemd. Een lezend programma moet alleen `*.txt` lezen.
7. Mislukt het herkennen, dan volgt na 60 s een nieuwe poging (bij `--eenmalig` direct). Na drie pogingen wordt de opname overgeslagen tot de volgende start.

whisper leest de audioformaten zelf (met de ingebouwde bibliotheek miniaudio) en zet ze om naar 16 kHz mono. Getest zijn WAV met 16-bit PCM (16 en 48 kHz, mono en stereo), WAV met 8 kHz µ-law, en mp3. Andere WAV-varianten (A-law, 24/32 bit, float) ondersteunt miniaudio volgens de eigen documentatie, maar die zijn niet getest.

## Tests

Zonder whisper (Windows en Linux):

```
python -m unittest discover -s tests -v
```

23 tests van de wachtrij, de mappen, de limiet, fouten en pogingen, modelkeuze, puntjes, spraakdetectie, de WAV-duur en de instellingen.

## Getest

- **Windows 11** (deze ontwikkel-pc, Python 3.13), `setup.ps1` met `-Modellen small` in een lege kopie:
  - whisper gedownload van GitHub, modellen met `-ModellenVan`.
  - Met de echte whisper omgezet: wav 16 kHz mono, wav 8 kHz µ-law, wav 48 kHz stereo (computerstem NL en EN) en een mp3 met een toon (wordt `...`).
  - Bewaakmodus: een bestand neergezet terwijl het programma liep, tekst na 15 s.
  - `--eenmalig`, `--controleer` en de afsluitcode via `start.cmd`.
  - Rekentijd met `small` en 4 threads: ca. 9 s per opname van 2 tot 11 s.
- **Ingebouwde Python 3.14.10**: gedownload van python.org en uitgevoerd, met een zoekpad zonder geïnstalleerde Python. Omzetten en de 23 unittests geslaagd; werkt ook als het programma vanuit een andere map wordt gestart. `-SysteemPython` ook getest (met 3.13).
- **Niet getest:**
  - een Windows-pc waarop nooit Python heeft gestaan (`py.exe` stond hier nog in `C:\Windows`, maar wordt dan niet gebruikt);
  - een pc zonder Visual C++ Redistributable. Wel getest: de melding bij een ontbrekende DLL, door `whisper-cli.exe` zonder zijn DLL's te starten;
  - het turbo-model op Windows (wel op de ALECS-servers via voicerec);
  - `setup.ps1 -Taak` (de geplande taak);
  - het echte starten zonder venster;
  - `install.sh` en de systemd-dienst: alleen gecontroleerd op syntaxis (`bash -n`). De onderdelen zijn overgenomen van de voicerec-installer, die op Ubuntu 24.04 en 26.04 wel getest is.
  - flac- en ogg-bestanden;
  - echte radiospraak (alleen computerstemmen).

## Bekende beperkingen

- **Verzonnen tekst** kan voorkomen bij ruis zonder spraakdetectie. De puntjesregel vangt dat maar deels af.
- **Puntjes zijn een schatting**: whisper geeft een zekerheid per woord, geen zekerheid dat het woord klopt. Bij twijfel is de opname de bron.
- Getallen komen soms als cijfers en soms als woorden.
- Bij een taalwissel binnen één opname geldt de taal van de eerste 30 seconden.
- Rekentijd: whisper verwerkt in blokken van 30 s. Op een server met 4 cores (Xeon D-1559) kost dat ca. 85 s per blok met turbo en ca. 26 s met small.
- `a.mp3` en `a.wav` geven allebei `a.txt`; alleen de oudste wordt omgezet, de andere wordt overgeslagen (staat in het log).
- Submappen worden niet bekeken.
- Windows: paden met tekens buiten de Windows-codepagina (bijv. Chinese tekens) zijn niet getest met `whisper-cli.exe`.
- De `.txt`-limiet telt alleen tekstbestanden. Andere bestanden in de uitvoermap blijven staan.
- Linux: de dienst gebruikt `ProtectSystem=full` in plaats van `strict`, zodat de mappen vrij te kiezen zijn.
