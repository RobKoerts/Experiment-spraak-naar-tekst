"""Spraak naar tekst met whisper-cli (whisper.cpp); onzekere woorden worden puntjes."""

import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import zlib
from dataclasses import dataclass
from typing import Callable, List, Optional, Sequence, Tuple

PUNTJES = "..."
STATUS_DLL_NOT_FOUND = 0xC0000135   # Windows: proces start niet omdat een DLL ontbreekt
# Verhouding origineel/gecomprimeerd waarboven tekst als herhalingslus geldt (zelfde grens als Whisper zelf).
MAX_COMPRESSIE = 2.4
_SPRAAK_REGEX = re.compile(r"Detected (\d+) speech segments")
_TAAL_REGEX = re.compile(r"auto-detected language: (\w+) \(p = ([\d.]+)\)")
# Geluidsaanduidingen zoals [Explosion], (BEEPING) en *muziek* zijn geen gesproken woorden.
_AANDUIDING_REGEX = re.compile(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|[♪♫]+")


class HerkenFout(Exception):
    """Herkennen van een opname is mislukt."""


class Gestopt(Exception):
    """Het programma wordt gestopt; de opname is niet verwerkt."""


@dataclass
class Woord:
    tekst: str
    zekerheid: float


@dataclass
class Resultaat:
    taal: str
    segmenten: List[List[Woord]]

    def gemiddelde_zekerheid(self) -> float:
        waarden = [w.zekerheid for segment in self.segmenten for w in segment]
        return sum(waarden) / len(waarden) if waarden else 0.0


def _is_leesteken(tekst: str) -> bool:
    return not any(teken.isalnum() for teken in tekst)


def woorden_uit_tokens(tokens: Sequence[dict]) -> List[Woord]:
    """
    Voegt tokens samen tot woorden. De zekerheid van een woord is het meetkundig gemiddelde van de
    zekerheden van zijn tokens; leestekens tellen niet mee.
    """
    woorden: List[Woord] = []
    deel_tekst, deel_log = "", []

    def rond_af():
        if not deel_tekst.strip():
            return
        zekerheid = math.exp(sum(deel_log) / len(deel_log)) if deel_log else 1.0
        # Eén teken kan over meerdere tokens verdeeld zijn; pas na samenvoegen is het geldige UTF-8.
        tekst = deel_tekst.strip().encode("utf-8", "surrogateescape").decode("utf-8", "replace")
        woorden.append(Woord(tekst, zekerheid))

    for token in tokens:
        tekst = token["text"]
        if tekst.startswith("[_"):
            continue  # besturingstoken (tijdcode, begin)
        if tekst.startswith(" "):
            rond_af()
            deel_tekst, deel_log = "", []
        deel_tekst += tekst
        if not _is_leesteken(tekst.encode("utf-8", "surrogateescape").decode("utf-8", "replace")) \
                or any(0xDC80 <= ord(teken) <= 0xDCFF for teken in tekst):
            deel_log.append(math.log(max(token["p"], 1e-6)))
    rond_af()
    return woorden


def _is_herhalingslus(tekst: str) -> bool:
    ruw = tekst.encode("utf-8")
    return len(ruw) > 0 and len(ruw) / len(zlib.compress(ruw)) > MAX_COMPRESSIE


def maak_tekst(resultaat: Resultaat, drempel: float) -> str:
    """Zet het resultaat om in platte tekst; woorden onder de drempel worden puntjes."""
    delen: List[str] = []
    for segment in resultaat.segmenten:
        ruwe_tekst = " ".join(w.tekst for w in segment)
        schone_tekst = _AANDUIDING_REGEX.sub(" ", ruwe_tekst)
        if _is_leesteken(schone_tekst) or _is_herhalingslus(ruwe_tekst):
            delen.append(PUNTJES)
            continue
        if schone_tekst != ruwe_tekst:
            segment = _zonder_aanduidingen(segment)
        for woord in segment:
            if not _is_leesteken(woord.tekst):
                delen.append(woord.tekst if woord.zekerheid >= drempel else PUNTJES)
            elif PUNTJES in woord.tekst or "…" in woord.tekst:
                delen.append(PUNTJES)  # whisper geeft zelf aan dat er iets ontbreekt
    if not any(deel != PUNTJES for deel in delen):
        return PUNTJES
    return " ".join(delen)


def _zonder_aanduidingen(segment: List[Woord]) -> List[Woord]:
    """Verwijdert woorden die binnen een geluidsaanduiding vallen."""
    tekst, grenzen = "", []
    for woord in segment:
        begin = len(tekst)
        tekst += woord.tekst + " "
        grenzen.append((begin, begin + len(woord.tekst)))
    bezet = [m.span() for m in _AANDUIDING_REGEX.finditer(tekst)]
    return [w for w, (b, e) in zip(segment, grenzen) if not any(b < m_eind and e > m_begin for m_begin, m_eind in bezet)]


def _procesvlaggen(lage_prioriteit: bool) -> int:
    """
    Op Windows: geen eigen consolevenster voor whisper (anders flitst er bij een taak zonder venster
    steeds een venster op) en zo nodig de laagste prioriteit. Op Linux erft whisper de prioriteit (os.nice).
    """
    if sys.platform != "win32":
        return 0
    vlaggen = subprocess.CREATE_NO_WINDOW
    if lage_prioriteit:
        vlaggen |= subprocess.IDLE_PRIORITY_CLASS
    return vlaggen


class Herkenner:
    def __init__(self, whisper: str, taalmodel: str, talen: Sequence[str], threads: int,
                 gestopt: Callable[[], bool] = lambda: False,
                 vad: Optional[Tuple[str, str, float]] = None,
                 lage_prioriteit: bool = False):
        """vad: (programma, model, drempel) voor spraakdetectie vooraf, of None om dat over te slaan."""
        self.whisper = whisper
        self.taalmodel = taalmodel
        self.talen = list(talen)
        self.threads = threads
        self._gestopt = gestopt
        self._vad = vad
        self._vlaggen = _procesvlaggen(lage_prioriteit)

    def bevat_spraak(self, audio: str, max_duur_s: float) -> bool:
        """Zonder spraakdetectie wordt aangenomen dat elke opname spraak bevat."""
        if self._vad is None:
            return True
        programma, model, drempel = self._vad
        uitvoer = self._voer_uit([programma, "-t", str(self.threads), "-f", audio, "-vm", model,
                                  "-vt", f"{drempel:g}", "-np"], max_duur_s)
        gevonden = _SPRAAK_REGEX.search(uitvoer)
        if not gevonden:
            raise HerkenFout(f"spraakdetectie gaf geen resultaat: {uitvoer[-300:].strip()}")
        return int(gevonden.group(1)) > 0

    def herken(self, audio: str, model: str, max_duur_s: float) -> Resultaat:
        if not self.bevat_spraak(audio, max_duur_s):
            return Resultaat("geen", [])
        taal = self._bepaal_taal(audio, max_duur_s)
        if taal is not None:
            return self._transcribeer(audio, model, taal, max_duur_s)
        # Herkende taal valt buiten de toegestane talen: probeer ze allemaal en neem de zekerste.
        pogingen = [self._transcribeer(audio, model, t, max_duur_s) for t in self.talen]
        return max(pogingen, key=Resultaat.gemiddelde_zekerheid)

    def _bepaal_taal(self, audio: str, max_duur_s: float) -> Optional[str]:
        if len(self.talen) == 1:
            return self.talen[0]
        uitvoer = self._whisper(["-m", self.taalmodel, "-f", audio, "-l", "auto", "-dl"], max_duur_s)
        gevonden = _TAAL_REGEX.search(uitvoer)
        if not gevonden:
            raise HerkenFout(f"whisper gaf geen taal terug: {uitvoer[-300:].strip()}")
        return gevonden.group(1) if gevonden.group(1) in self.talen else None

    def _transcribeer(self, audio: str, model: str, taal: str, max_duur_s: float) -> Resultaat:
        with tempfile.TemporaryDirectory(prefix="spraaktekst-") as werkmap:
            basis = os.path.join(werkmap, "uit")
            # -nf: geen terugval op hogere temperatuur. Bij temperatuur > 0 berekent whisper.cpp de
            # zekerheid over geschaalde waarden, waardoor onzin een zekerheid van bijna 1 krijgt.
            # -mc 0: geen context uit vorige blokken, zodat een fout zich niet voortplant.
            uitvoer = self._whisper(["-m", model, "-f", audio, "-l", taal, "-nf", "-sns", "-mc", "0",
                                     "-ojf", "-of", basis], max_duur_s)
            try:
                with open(basis + ".json", "rb") as bestand:
                    inhoud = json.loads(bestand.read().decode("utf-8", "surrogateescape"))
                segmenten = [woorden_uit_tokens(s["tokens"]) for s in inhoud["transcription"]]
            except (OSError, ValueError, KeyError) as fout:
                raise HerkenFout(f"geen bruikbare uitvoer van whisper ({fout!r}): {uitvoer[-300:].strip()}") from fout
        return Resultaat(taal, [s for s in segmenten if s])

    def _whisper(self, argumenten: List[str], max_duur_s: float) -> str:
        return self._voer_uit([self.whisper, "-t", str(self.threads), *argumenten], max_duur_s)

    def _voer_uit(self, opdracht: List[str], max_duur_s: float) -> str:
        naam = os.path.basename(opdracht[0])
        with tempfile.TemporaryFile() as log:
            try:
                proces = subprocess.Popen(opdracht, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                          creationflags=self._vlaggen)
            except OSError as fout:
                raise HerkenFout(f"{naam} kon niet gestart worden: {fout}") from fout
            einde = time.monotonic() + max_duur_s
            try:
                while proces.poll() is None:
                    if self._gestopt():
                        raise Gestopt()
                    if time.monotonic() > einde:
                        raise HerkenFout(f"{naam} duurde langer dan {max_duur_s:.0f} s")
                    time.sleep(0.1)
            finally:
                if proces.poll() is None:
                    proces.kill()
                    proces.wait()
            log.seek(0)
            uitvoer = log.read().decode("utf-8", "replace")
        if proces.returncode != 0:
            if self._gestopt():
                # Ctrl+C in een Windows-console stopt whisper ook; dat is geen fout van de opname.
                raise Gestopt()
            if proces.returncode in (STATUS_DLL_NOT_FOUND, STATUS_DLL_NOT_FOUND - 2 ** 32):
                raise HerkenFout(f"{naam} start niet: een DLL ontbreekt (op Windows meestal de Microsoft Visual "
                                 "C++ Redistributable x64; zie README)")
            raise HerkenFout(f"{naam} eindigde met code {proces.returncode}: {uitvoer[-300:].strip()}")
        return uitvoer
