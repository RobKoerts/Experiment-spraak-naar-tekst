"""Bovengrens van de duur van een audiobestand, voor de tijdslimiet van whisper."""

import os
import struct
from typing import Optional

# Laagste bitrate die bij gecomprimeerde spraak voorkomt (mp3, ogg, flac); geeft een ruime bovengrens.
MIN_BITRATE_BPS = 8000


def wav_duur_s(pad: str) -> Optional[float]:
    """Duur uit de WAV-kop (byte rate en grootte van het data-blok), of None als de kop niet te lezen is."""
    try:
        with open(pad, "rb") as bestand:
            kop = bestand.read(12)
            if len(kop) < 12 or kop[:4] != b"RIFF" or kop[8:12] != b"WAVE":
                return None
            byte_rate = None
            while True:
                blokkop = bestand.read(8)
                if len(blokkop) < 8:
                    return None
                soort, grootte = blokkop[:4], struct.unpack("<I", blokkop[4:])[0]
                if soort == b"fmt ":
                    fmt = bestand.read(grootte)
                    if len(fmt) < 12:
                        return None
                    byte_rate = struct.unpack("<I", fmt[8:12])[0]
                    if grootte % 2:
                        bestand.seek(1, os.SEEK_CUR)
                elif soort == b"data":
                    if not byte_rate:
                        return None
                    # Een opname die met 'onbekende lengte' is geschreven heeft grootte 0 of 0xFFFFFFFF.
                    if grootte in (0, 0xFFFFFFFF):
                        grootte = os.path.getsize(pad) - bestand.tell()
                    return grootte / byte_rate
                else:
                    bestand.seek(grootte + grootte % 2, os.SEEK_CUR)
    except OSError:
        return None


def max_duur_s(pad: str, grootte: int) -> float:
    """Duur van een WAV uit de kop; voor andere formaten een bovengrens uit de bestandsgrootte."""
    if pad.lower().endswith(".wav"):
        duur = wav_duur_s(pad)
        if duur is not None:
            return duur
    return grootte * 8 / MIN_BITRATE_BPS
