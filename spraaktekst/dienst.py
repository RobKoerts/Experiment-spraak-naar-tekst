"""Bewaakt de invoermap en zet elke nieuwe opname om in een tekstbestand, volledig lokaal."""

import argparse
import logging
import logging.handlers
import os
import signal
import sys
import time
from typing import Dict, List, Optional, Set, Tuple

from . import config
from .audioduur import max_duur_s
from .config import Config, ConfigFout
from .herkenner import Gestopt, Herkenner, HerkenFout, maak_tekst

log = logging.getLogger("spraaktekst")

POLL_INTERVAL_S = 2.0
ONDERHOUD_INTERVAL_S = 300
MAX_POGINGEN = 3
WACHT_NA_FOUT_S = 60
MAX_DUUR_BASIS_S = 600
MAX_DUUR_PER_AUDIO_S = 20   # ruim boven de gemeten ca. 2,5 s rekentijd per seconde audio
DEEL = ".part"


class Verwerkt:
    """
    Onthoudt welke opnames al verwerkt zijn. Nodig omdat een tekst eerder weggegooid kan worden dan
    de opname (limiet van de uitvoermap); zonder deze lijst zou de opname dan opnieuw herkend worden.
    """

    def __init__(self, pad: str, invoermap: str):
        self.pad = pad
        bestaand = set(os.listdir(invoermap))
        self._namen: Set[str] = set()
        if os.path.exists(pad):
            with open(pad, encoding="utf-8") as bestand:
                self._namen = {regel for regel in bestand.read().splitlines() if regel in bestaand}
        self._schrijf_alles()

    def __contains__(self, naam: str) -> bool:
        return naam in self._namen

    def voeg_toe(self, naam: str):
        self._namen.add(naam)
        with open(self.pad, "a", encoding="utf-8") as bestand:
            bestand.write(naam + "\n")

    def ruim_op(self, bestaand: Set[str]):
        """Vergeet opnames die niet meer bestaan, zodat de lijst niet onbeperkt groeit."""
        if not self._namen <= bestaand:
            self._namen &= bestaand
            self._schrijf_alles()

    def _schrijf_alles(self):
        tijdelijk = self.pad + ".nieuw"
        with open(tijdelijk, "w", encoding="utf-8") as bestand:
            bestand.writelines(naam + "\n" for naam in sorted(self._namen))
        os.replace(tijdelijk, self.pad)


class Tekstmap:
    """Schrijft teksten in één keer weg (eerst .part) en houdt de map onder de limiet; oudste tekst eerst weg."""

    def __init__(self, pad: str, max_bytes: int):
        self.pad = pad
        self.max_bytes = max_bytes
        os.makedirs(pad, exist_ok=True)
        for naam in os.listdir(pad):
            if naam.endswith(".txt" + DEEL):
                os.remove(os.path.join(pad, naam))   # van een onderbroken eerdere run
        self.houd_binnen_limiet()

    def _teksten(self) -> List[Tuple[float, str, int]]:
        teksten = []
        for item in os.scandir(self.pad):
            if item.name.endswith(".txt") and item.is_file():
                try:
                    info = item.stat()
                except FileNotFoundError:
                    continue
                teksten.append((info.st_mtime, item.path, info.st_size))
        return sorted(teksten)

    def houd_binnen_limiet(self, behoud: str = ""):
        if not self.max_bytes:
            return
        teksten = self._teksten()
        bezet = sum(grootte for _, _, grootte in teksten)
        for _, pad, grootte in teksten:
            if bezet <= self.max_bytes:
                break
            if pad == behoud:
                continue
            os.remove(pad)
            bezet -= grootte
            log.info("%s verwijderd (limiet uitvoermap %d bytes)", os.path.basename(pad), self.max_bytes)

    def schrijf(self, naam: str, tekst: str) -> bool:
        data = (tekst + "\n").encode("utf-8")
        if self.max_bytes and len(data) > self.max_bytes:
            log.error("%s (%d bytes) is groter dan de limiet van de uitvoermap; niet opgeslagen", naam, len(data))
            return False
        doel = os.path.join(self.pad, naam)
        with open(doel + DEEL, "wb") as bestand:
            bestand.write(data)
        os.replace(doel + DEEL, doel)
        self.houd_binnen_limiet(behoud=doel)
        return True


class Dienst:
    def __init__(self, cfg: Config, eenmalig: bool = False):
        self.cfg = cfg
        self.eenmalig = eenmalig
        self.gestopt = False
        self.mislukt: Set[str] = set()
        self.tekstmap = Tekstmap(cfg.uitvoermap, cfg.max_map_bytes)
        self.verwerkt = Verwerkt(cfg.statusbestand, cfg.invoermap)
        self.herkenner = Herkenner(cfg.whisper, cfg.snel_model, cfg.talen, cfg.threads, lambda: self.gestopt,
                                   cfg.vad, cfg.lage_prioriteit)
        self._fouten: Dict[str, Tuple[int, float]] = {}   # naam -> (aantal pogingen, tijd volgende poging)
        self._snel = False

    @staticmethod
    def tekstnaam(audionaam: str) -> str:
        return os.path.splitext(audionaam)[0] + ".txt"

    def _wachtrij(self) -> List[Tuple[str, int]]:
        """Opnames (naam, grootte) die nu aan de beurt zijn, oudste eerst."""
        rij = []
        stabiel_voor = time.time() - (0 if self.eenmalig else self.cfg.wacht_s)
        for item in os.scandir(self.cfg.invoermap):
            if not item.name.lower().endswith(self.cfg.extensies) or item.name in self.verwerkt \
                    or not self._mag_nu(item.name):
                continue
            try:
                info = item.stat()
            except FileNotFoundError:
                continue  # intussen verwijderd
            # Een bestand dat nog geschreven of gekopieerd wordt, komt pas aan de beurt als het even niet verandert.
            if info.st_size > 0 and info.st_mtime <= stabiel_voor and item.is_file():
                rij.append((info.st_mtime, item.name, info.st_size))
        return [(naam, grootte) for _, naam, grootte in sorted(rij)]

    def _mag_nu(self, naam: str) -> bool:
        pogingen, volgende = self._fouten.get(naam, (0, 0.0))
        return pogingen < MAX_POGINGEN and time.monotonic() >= volgende

    def _kies_model(self, wachtend: int) -> str:
        snel = self.cfg.snel_model != self.cfg.model and wachtend > self.cfg.wachtrij_snel
        if snel != self._snel:
            log.info("%d opnames in de wachtrij: overschakelen naar het %s model", wachtend,
                     "snelle" if snel else "nauwkeurige")
            self._snel = snel
        return self.cfg.snel_model if snel else self.cfg.model

    def verwerk(self, naam: str, grootte: int, wachtend: int):
        audio = os.path.join(self.cfg.invoermap, naam)
        tekstnaam = self.tekstnaam(naam)
        if os.path.exists(os.path.join(self.cfg.uitvoermap, tekstnaam)):
            log.info("%s overgeslagen: %s bestaat al", naam, tekstnaam)
            self.verwerkt.voeg_toe(naam)
            return
        model = self._kies_model(wachtend)
        max_duur = MAX_DUUR_BASIS_S + MAX_DUUR_PER_AUDIO_S * max_duur_s(audio, grootte)
        begin = time.monotonic()
        try:
            resultaat = self.herkenner.herken(audio, model, max_duur)
        except HerkenFout as fout:
            self._meld_fout(naam, audio, fout)
            return
        if self.tekstmap.schrijf(tekstnaam, maak_tekst(resultaat, self.cfg.drempel)):
            woorden = [w for segment in resultaat.segmenten for w in segment]
            log.info("Tekst gemaakt: %s (taal %s, model %s, %d woorden waarvan %d onzeker, %.0f s rekentijd, "
                     "nog %d in wachtrij)", tekstnaam, resultaat.taal, os.path.basename(model), len(woorden),
                     sum(w.zekerheid < self.cfg.drempel for w in woorden), time.monotonic() - begin, wachtend)
        self.verwerkt.voeg_toe(naam)
        self._fouten.pop(naam, None)

    def _meld_fout(self, naam: str, audio: str, fout: HerkenFout):
        if not os.path.exists(audio):
            log.warning("%s is tijdens het herkennen verwijderd", naam)
            return
        pogingen = self._fouten.get(naam, (0, 0.0))[0] + 1
        wacht = 0 if self.eenmalig else WACHT_NA_FOUT_S
        self._fouten[naam] = (pogingen, time.monotonic() + wacht)
        log.error("Herkennen van %s mislukt (poging %d van %d): %s", naam, pogingen, MAX_POGINGEN, fout)
        if pogingen >= MAX_POGINGEN:
            self.mislukt.add(naam)
            log.error("%s wordt overgeslagen tot de volgende start", naam)

    def _onderhoud(self):
        self.tekstmap.houd_binnen_limiet()
        bestaand = set(os.listdir(self.cfg.invoermap))
        self.verwerkt.ruim_op(bestaand)
        self._fouten = {naam: fout for naam, fout in self._fouten.items() if naam in bestaand}

    def _meld_start(self):
        cfg = self.cfg
        log.info("Invoer: %s (%s)", cfg.invoermap, ", ".join(cfg.extensies))
        log.info("Uitvoer: %s (%s)", cfg.uitvoermap,
                 f"limiet {cfg.max_map_bytes} bytes" if cfg.max_map_bytes else "geen limiet")
        log.info("whisper: %s", cfg.whisper)
        if cfg.snel_model != cfg.model:
            log.info("Talen %s, model %s, bij meer dan %d wachtend %s, drempel %.2f, %d threads",
                     "/".join(cfg.talen), os.path.basename(cfg.model), cfg.wachtrij_snel,
                     os.path.basename(cfg.snel_model), cfg.drempel, cfg.threads)
        else:
            log.info("Talen %s, model %s, drempel %.2f, %d threads", "/".join(cfg.talen),
                     os.path.basename(cfg.model), cfg.drempel, cfg.threads)
        log.info("Spraakdetectie vooraf: %s", "uit" if cfg.vad is None else
                 f"{os.path.basename(cfg.vad[1])}, drempel {cfg.vad[2]:g}")

    def draai(self) -> int:
        """Geeft 0 als alles gelukt is, 1 als er in eenmalige modus opnames mislukt zijn."""
        self._meld_start()
        volgend_onderhoud = time.monotonic() + ONDERHOUD_INTERVAL_S
        while not self.gestopt:
            rij = self._wachtrij()
            if rij:
                naam, grootte = rij[0]
                try:
                    self.verwerk(naam, grootte, len(rij) - 1)
                except Gestopt:
                    log.info("Herkennen van %s afgebroken; gebeurt bij de volgende start opnieuw", naam)
            elif self.eenmalig:
                break
            else:
                self._wacht(POLL_INTERVAL_S)
            if time.monotonic() >= volgend_onderhoud:
                self._onderhoud()
                volgend_onderhoud = time.monotonic() + ONDERHOUD_INTERVAL_S
        if self.eenmalig and not self.gestopt:
            log.info("Klaar%s", f"; mislukt: {', '.join(sorted(self.mislukt))}" if self.mislukt else "")
        log.info("Gestopt")
        return 1 if self.mislukt else 0

    def _wacht(self, seconden: float):
        einde = time.monotonic() + seconden
        while not self.gestopt and time.monotonic() < einde:
            time.sleep(0.1)


def _stel_logging_in(logbestand: str):
    handlers: List[logging.Handler] = []
    if sys.stdout is not None:   # pythonw (Windows-taak zonder venster) heeft geen stdout
        handlers.append(logging.StreamHandler(sys.stdout))
    if logbestand:
        os.makedirs(os.path.dirname(logbestand) or ".", exist_ok=True)
        handlers.append(logging.handlers.RotatingFileHandler(logbestand, maxBytes=1_000_000, backupCount=3,
                                                             encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers,
                        force=True)


def _standaard_config() -> str:
    return os.path.join(config.PROGRAMMAMAP, "spraaktekst.ini")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="spraaktekst", description=__doc__)
    parser.add_argument("--config", default=_standaard_config(), help="pad naar spraaktekst.ini")
    parser.add_argument("--eenmalig", action="store_true",
                        help="verwerk wat er nu in de invoermap staat en stop daarna")
    parser.add_argument("--invoermap", default="", help="gaat voor [mappen] invoermap")
    parser.add_argument("--uitvoermap", default="", help="gaat voor [mappen] uitvoermap")
    parser.add_argument("--controleer", action="store_true", help="controleer alleen de instellingen")
    args = parser.parse_args(argv)
    _stel_logging_in("")
    try:
        cfg = config.laad(args.config, args.invoermap, args.uitvoermap)
        if args.controleer:
            log.info("Instellingen in orde: %s", os.path.abspath(args.config))
            return 0
        _stel_logging_in(cfg.logbestand)
        if cfg.lage_prioriteit and hasattr(os, "nice"):
            os.nice(19)   # Linux: whisper erft dit; op Windows krijgt whisper zelf een lage prioriteit
        dienst = Dienst(cfg, args.eenmalig)
    except ConfigFout as fout:
        log.error("Configuratiefout: %s", fout)
        return 2
    except OSError as fout:
        log.error("Opstarten mislukt: %s", fout)
        return 1

    def stop(_signum, _frame):
        dienst.gestopt = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    return dienst.draai()
