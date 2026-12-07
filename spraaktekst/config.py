"""Instellingen uit spraaktekst.ini. Relatieve paden gelden vanaf de map van het ini-bestand."""

import configparser
import os
import shutil
import sys
from dataclasses import dataclass
from typing import List, Optional, Tuple

PROGRAMMAMAP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE = ".exe" if sys.platform == "win32" else ""
WHISPER_NAAM = "whisper-cli" + EXE
VAD_NAAM = "whisper-vad-speech-segments" + EXE
STATUSNAAM = ".spraaktekst-verwerkt.lijst"
STANDAARD_EXTENSIES = "mp3, wav, flac, ogg"   # wat whisper-cli 1.8.3 zelf kan lezen


class ConfigFout(Exception):
    """Ongeldige of onvolledige instellingen."""


@dataclass
class Config:
    invoermap: str
    uitvoermap: str
    statusbestand: str
    extensies: Tuple[str, ...]
    wacht_s: float
    max_map_bytes: int            # 0 = geen limiet
    whisper: str
    model: str
    snel_model: str
    wachtrij_snel: int
    talen: List[str]
    drempel: float
    threads: int
    vad: Optional[Tuple[str, str, float]] = None   # (programma, model, drempel)
    lage_prioriteit: bool = True
    logbestand: str = ""


def _zoek_whisper() -> str:
    """Eerst whisper/ naast het programma (Windows-setup), dan het zoekpad, dan de vaste Linux-plekken."""
    kandidaten = [os.path.join(PROGRAMMAMAP, "whisper", WHISPER_NAAM), shutil.which(WHISPER_NAAM),
                  "/opt/spraaktekst/whisper/whisper-cli", "/usr/bin/whisper-cli"]
    for kandidaat in kandidaten:
        if kandidaat and os.path.isfile(kandidaat):
            return kandidaat
    raise ConfigFout(f"{WHISPER_NAAM} niet gevonden; vul [herkenning] whisper in of draai de installatie")


class _Ini:
    def __init__(self, pad: str):
        self.map = os.path.dirname(os.path.abspath(pad))
        self._parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=(";", "#"))
        try:
            with open(pad, encoding="utf-8-sig") as bestand:
                self._parser.read_file(bestand)
        except OSError as fout:
            raise ConfigFout(f"{pad} niet te lezen: {fout}") from fout
        except configparser.Error as fout:
            raise ConfigFout(f"{pad} is geen geldig ini-bestand: {fout}") from fout

    def tekst(self, sectie: str, sleutel: str, standaard: str = "") -> str:
        waarde = self._parser.get(sectie, sleutel, fallback="").strip()
        return waarde or standaard

    def pad(self, sectie: str, sleutel: str, standaard: str = "") -> str:
        waarde = os.path.expandvars(os.path.expanduser(self.tekst(sectie, sleutel, standaard)))
        if not waarde:
            return ""
        return os.path.normpath(os.path.join(self.map, waarde))

    def getal(self, sectie: str, sleutel: str, standaard: str, soort=float):
        waarde = self.tekst(sectie, sleutel, standaard)
        try:
            return soort(waarde.replace(",", ".") if soort is float else waarde)
        except ValueError as fout:
            raise ConfigFout(f"[{sectie}] {sleutel} = {waarde!r} is geen geldig getal") from fout

    def ja_nee(self, sectie: str, sleutel: str, standaard: str) -> bool:
        waarde = self.tekst(sectie, sleutel, standaard).lower()
        if waarde in ("ja", "j", "true", "1", "aan"):
            return True
        if waarde in ("nee", "n", "false", "0", "uit"):
            return False
        raise ConfigFout(f"[{sectie}] {sleutel} = {waarde!r}: gebruik ja of nee")


def laad(pad: str, invoermap: str = "", uitvoermap: str = "") -> Config:
    """Leest en controleert de instellingen. invoermap/uitvoermap van de opdrachtregel gaan voor."""
    ini = _Ini(pad)
    invoer = os.path.abspath(invoermap) if invoermap else ini.pad("mappen", "invoermap")
    uitvoer = os.path.abspath(uitvoermap) if uitvoermap else ini.pad("mappen", "uitvoermap")
    if not invoer:
        raise ConfigFout("[mappen] invoermap is niet ingevuld")
    if not uitvoer:
        raise ConfigFout("[mappen] uitvoermap is niet ingevuld")
    if not os.path.isdir(invoer):
        raise ConfigFout(f"invoermap {invoer} bestaat niet")
    if os.path.normcase(os.path.realpath(invoer)) == os.path.normcase(os.path.realpath(uitvoer)):
        raise ConfigFout("invoermap en uitvoermap moeten verschillende mappen zijn")

    extensies = tuple("." + e.strip().lower().lstrip(".")
                      for e in ini.tekst("mappen", "extensies", STANDAARD_EXTENSIES).split(",") if e.strip())
    if not extensies:
        raise ConfigFout("[mappen] extensies is leeg")
    wacht_s = ini.getal("mappen", "wacht_s", "5")
    if wacht_s < 0:
        raise ConfigFout("[mappen] wacht_s mag niet negatief zijn")
    max_mb = ini.getal("mappen", "max_map_mb", "0")
    if max_mb < 0:
        raise ConfigFout("[mappen] max_map_mb mag niet negatief zijn (0 = geen limiet)")

    drempel = ini.getal("herkenning", "woord_drempel", "0.40")
    if not 0 <= drempel <= 1:
        raise ConfigFout("[herkenning] woord_drempel moet tussen 0 en 1 liggen")
    threads = ini.getal("herkenning", "threads", "4", int)
    if threads < 1:
        raise ConfigFout("[herkenning] threads moet minimaal 1 zijn")
    talen = [t.strip().lower() for t in ini.tekst("herkenning", "talen", "nl, en").split(",") if t.strip()]
    if not talen:
        raise ConfigFout("[herkenning] talen is leeg")

    whisper = ini.pad("herkenning", "whisper") or _zoek_whisper()
    model = ini.pad("herkenning", "model")
    if not model:
        raise ConfigFout("[herkenning] model is niet ingevuld")
    snel_model = ini.pad("herkenning", "snel_model") or model
    vad = None
    vad_model = ini.pad("herkenning", "vad_model")
    if vad_model:
        vad_drempel = ini.getal("herkenning", "vad_drempel", "0.2")
        if not 0 < vad_drempel < 1:
            raise ConfigFout("[herkenning] vad_drempel moet tussen 0 en 1 liggen")
        vad = (os.path.join(os.path.dirname(whisper), VAD_NAAM), vad_model, vad_drempel)

    cfg = Config(
        invoermap=invoer,
        uitvoermap=uitvoer,
        statusbestand=ini.pad("mappen", "statusbestand") or os.path.join(uitvoer, STATUSNAAM),
        extensies=extensies,
        wacht_s=wacht_s,
        max_map_bytes=int(max_mb * 1000 * 1000),
        whisper=whisper,
        model=model,
        snel_model=snel_model,
        wachtrij_snel=ini.getal("herkenning", "wachtrij_snel", "10", int),
        talen=talen,
        drempel=drempel,
        threads=threads,
        vad=vad,
        lage_prioriteit=ini.ja_nee("herkenning", "lage_prioriteit", "ja"),
        logbestand=ini.pad("algemeen", "logbestand"),
    )
    bestanden = [("whisper", cfg.whisper), ("model", cfg.model), ("snel_model", cfg.snel_model)]
    if vad is not None:
        bestanden += [("spraakdetectieprogramma", vad[0]), ("vad_model", vad[1])]
    for naam, bestand in bestanden:
        if not os.path.isfile(bestand):
            raise ConfigFout(f"{naam}: {bestand} bestaat niet")
    return cfg
