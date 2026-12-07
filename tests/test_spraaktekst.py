"""
Tests zonder whisper (Windows en Linux), vanuit de hoofdmap:
    python -m unittest discover -s tests -v
"""

import os
import shutil
import struct
import sys
import tempfile
import textwrap
import time
import unittest
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from spraaktekst import config  # noqa: E402
from spraaktekst.audioduur import max_duur_s, wav_duur_s  # noqa: E402
from spraaktekst.config import Config, ConfigFout  # noqa: E402
from spraaktekst.dienst import Dienst, Tekstmap  # noqa: E402
from spraaktekst.herkenner import Herkenner, HerkenFout, Resultaat, Woord, maak_tekst, woorden_uit_tokens  # noqa: E402


class NepHerkenner:
    def __init__(self, woorden=20):
        self.aantal, self.woorden, self.modellen, self.bestanden, self.faal = 0, woorden, [], [], set()

    def herken(self, audio, model, _max_duur):
        self.aantal += 1
        self.modellen.append(model)
        self.bestanden.append(os.path.basename(audio))
        if os.path.basename(audio) in self.faal:
            raise HerkenFout("nagebootste fout")
        return Resultaat("nl", [[Woord(f"woord{i}", 0.9) for i in range(self.woorden)]])


class Basis(unittest.TestCase):
    def setUp(self):
        self.basis = tempfile.mkdtemp(prefix="spraaktekst-test-")
        self.addCleanup(shutil.rmtree, self.basis)
        self.invoer, self.uitvoer = os.path.join(self.basis, "invoer"), os.path.join(self.basis, "uitvoer")
        os.mkdir(self.invoer)

    def bestand(self, naam, leeftijd=60, inhoud=b"x" * 100, map_pad=None):
        pad = os.path.join(map_pad or self.invoer, naam)
        with open(pad, "wb") as f:
            f.write(inhoud)
        os.utime(pad, (time.time() - leeftijd,) * 2)
        return pad


class DienstTest(Basis):
    def dienst(self, limiet=0, herkenner=None, eenmalig=False, snel="small"):
        cfg = Config(self.invoer, self.uitvoer, os.path.join(self.basis, "status"), (".mp3", ".wav"), 5, limiet,
                     "whisper", "turbo", snel, 10, ["nl", "en"], 0.4, 4)
        d = Dienst(cfg, eenmalig)
        d.herkenner = herkenner or NepHerkenner()
        return d

    def verwerk_alles(self, d, na_elk=lambda: None):
        while rij := d._wachtrij():
            d.verwerk(rij[0][0], rij[0][1], len(rij) - 1)
            na_elk()

    def teksten(self):
        return sorted(n for n in os.listdir(self.uitvoer) if n.endswith(".txt"))

    def test_mp3_en_wav_andere_bestanden_niet(self):
        self.bestand("a.mp3")
        self.bestand("b.WAV")
        self.bestand("c.txt")
        self.bestand("d.mp3.part")
        self.bestand("leeg.wav", inhoud=b"")
        self.verwerk_alles(self.dienst())
        self.assertEqual(self.teksten(), ["a.txt", "b.txt"])
        with open(os.path.join(self.uitvoer, "a.txt"), encoding="utf-8") as f:
            self.assertTrue(f.read().startswith("woord0 woord1 "))

    def test_zelfde_naam_andere_extensie_een_keer(self):
        self.bestand("a.mp3", 20)
        self.bestand("a.wav", 10)
        h = NepHerkenner()
        self.verwerk_alles(self.dienst(herkenner=h))
        self.assertEqual(h.bestanden, ["a.mp3"])
        self.assertEqual(self.teksten(), ["a.txt"])

    def test_bestand_in_aanmaak_wacht(self):
        self.bestand("nieuw.wav", leeftijd=0)
        self.assertEqual(self.dienst()._wachtrij(), [])
        self.assertEqual(len(self.dienst(eenmalig=True)._wachtrij()), 1)

    def test_limiet_en_oudste_eerst(self):
        limiet = 5_000
        for i in range(60):
            self.bestand(f"o{i:03}.mp3", leeftijd=1000 - i)
        d, hoogste = self.dienst(limiet), [0]

        def meet():
            hoogste[0] = max(hoogste[0], sum(os.path.getsize(os.path.join(self.uitvoer, n)) for n in self.teksten()))
        self.verwerk_alles(d, meet)
        self.assertLessEqual(hoogste[0], limiet)
        over = self.teksten()
        self.assertEqual(over, [f"o{i:03}.txt" for i in range(60 - len(over), 60)])
        self.assertGreater(len(over), 10)

    def test_verwijderde_tekst_wordt_niet_opnieuw_gemaakt(self):
        for i in range(60):
            self.bestand(f"o{i:03}.mp3", leeftijd=1000 - i)
        self.verwerk_alles(self.dienst(5_000))
        nieuw = NepHerkenner()
        self.verwerk_alles(self.dienst(5_000, nieuw))
        self.assertEqual(nieuw.aantal, 0)

    def test_status_vergeet_verwijderde_opnames(self):
        self.bestand("a.mp3")
        d = self.dienst()
        self.verwerk_alles(d)
        os.remove(os.path.join(self.invoer, "a.mp3"))
        d._onderhoud()
        with open(d.cfg.statusbestand, encoding="utf-8") as f:
            self.assertEqual(f.read(), "")

    def test_onvolledig_bestand_wordt_opgeruimd(self):
        os.mkdir(self.uitvoer)
        self.bestand("a.txt.part", map_pad=self.uitvoer)
        self.bestand("ander.dat", map_pad=self.uitvoer)
        self.dienst()
        self.assertEqual(sorted(os.listdir(self.uitvoer)), ["ander.dat"])

    def test_limiet_laat_andere_bestanden_staan(self):
        os.mkdir(self.uitvoer)
        self.bestand("ander.dat", inhoud=b"x" * 10_000, map_pad=self.uitvoer)
        for i in range(5):
            self.bestand(f"{i}.txt", leeftijd=100 - i, inhoud=b"x" * 400, map_pad=self.uitvoer)
        Tekstmap(self.uitvoer, 1_000)
        self.assertEqual(sorted(os.listdir(self.uitvoer)), ["3.txt", "4.txt", "ander.dat"])

    def test_fout_blokkeert_de_rest_niet(self):
        self.bestand("a.mp3", 10)
        self.bestand("b.mp3", 5)
        h = NepHerkenner()
        h.faal = {"a.mp3"}
        self.verwerk_alles(self.dienst(herkenner=h))
        self.assertEqual(self.teksten(), ["b.txt"])

    def test_eenmalig_drie_pogingen_en_foutcode(self):
        self.bestand("a.mp3", 10)
        self.bestand("b.mp3", 5)
        h = NepHerkenner()
        h.faal = {"a.mp3"}
        d = self.dienst(herkenner=h, eenmalig=True)
        self.assertEqual(d.draai(), 1)
        self.assertEqual(h.bestanden.count("a.mp3"), 3)
        self.assertEqual(self.teksten(), ["b.txt"])

    def test_eenmalig_zonder_fouten(self):
        self.bestand("a.wav")
        self.assertEqual(self.dienst(eenmalig=True).draai(), 0)
        self.assertEqual(self.teksten(), ["a.txt"])

    def test_modelkeuze(self):
        for i in range(15):
            self.bestand(f"o{i:02}.mp3", 100 - i)
        h = NepHerkenner()
        self.verwerk_alles(self.dienst(herkenner=h))
        self.assertEqual(h.modellen, ["small"] * 4 + ["turbo"] * 11)

    def test_een_model(self):
        for i in range(15):
            self.bestand(f"o{i:02}.mp3", 100 - i)
        h = NepHerkenner()
        self.verwerk_alles(self.dienst(herkenner=h, snel="turbo"))
        self.assertEqual(h.modellen, ["turbo"] * 15)


class TekstTest(unittest.TestCase):
    def test_puntjes(self):
        def m(*segmenten):
            return maak_tekst(Resultaat("nl", list(segmenten)), 0.4)
        self.assertEqual(m([Woord("Goed", 0.9), Woord("xx.", 0.1), Woord("dag.", 0.8)]), "Goed ... dag.")
        self.assertEqual(m(), "...")
        self.assertEqual(m([Woord("[Explosion]", 0.9)]), "...")
        self.assertEqual(m([Woord("(zachte", 0.9), Woord("muziek)", 0.9), Woord("Hallo", 0.9)]), "Hallo")
        self.assertEqual(m([Woord("over", 0.9)] * 60), "...")
        self.assertEqual(m([Woord("ja", 0.1)], [Woord("nee", 0.1)]), "...")
        self.assertEqual(m([Woord("-", 1.0), Woord("Ja", 0.9)]), "Ja")

    def test_gesplitst_utf8_teken(self):
        woorden = woorden_uit_tokens([{"text": "[_BEG_]", "p": 1}, {"text": " caf", "p": 0.9},
                                      {"text": "\udcc3", "p": 0.9}, {"text": "\udca9", "p": 0.9}])
        self.assertEqual([w.tekst for w in woorden], ["café"])


class ProgrammaTest(Basis):
    """Roept een klein Python-script aan in plaats van whisper."""

    def script(self, code):
        pad = os.path.join(self.basis, "nep.py")
        with open(pad, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent(code))
        return [sys.executable, pad]

    def test_foutcode_en_tijdslimiet(self):
        h = Herkenner("x", "m", ["nl"], 1)
        with self.assertRaises(HerkenFout):
            h._voer_uit(self.script("import sys; sys.exit(3)"), 30)
        begin = time.monotonic()
        with self.assertRaises(HerkenFout):
            h._voer_uit(self.script("import time; time.sleep(30)"), 1)
        self.assertLess(time.monotonic() - begin, 10)
        with self.assertRaises(HerkenFout):
            h._voer_uit([os.path.join(self.basis, "bestaat-niet")], 5)

    def test_spraakdetectie(self):
        def met_vad(uitvoer, code=0):
            opdracht = self.script(f"import sys; print({uitvoer!r}); sys.exit({code})")
            h = Herkenner("bestaat-niet", "m", ["nl"], 1, vad=(opdracht[0], "model", 0.2))
            h._voer_uit = lambda o, d, _v=h._voer_uit: _v(opdracht + o[1:], d)
            return h
        geen = met_vad("Detected 0 speech segments:")
        self.assertFalse(geen.bevat_spraak("x.wav", 30))
        self.assertEqual(maak_tekst(geen.herken("x.wav", "m", 30), 0.4), "...")   # whisper wordt niet gestart
        self.assertTrue(met_vad("Detected 2 speech segments:").bevat_spraak("x.wav", 30))
        for fout in (met_vad("iets anders"), met_vad("Detected 0 speech segments:", 1)):
            with self.assertRaises(HerkenFout):
                fout.bevat_spraak("x.wav", 30)
        self.assertTrue(Herkenner("x", "m", ["nl"], 1).bevat_spraak("x.wav", 5))


class AudioduurTest(Basis):
    def test_pcm_wav(self):
        pad = os.path.join(self.invoer, "a.wav")
        with wave.open(pad, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(48000)
            w.writeframes(b"\0" * 4 * 48000 * 3)
        self.assertAlmostEqual(wav_duur_s(pad), 3.0)

    def test_mulaw_wav_met_extra_blok(self):
        fmt = struct.pack("<HHIIHHH", 7, 1, 8000, 8000, 1, 8, 0)
        lijst = b"INFO" + b"x" * 5     # oneven grootte: opvulbyte
        data = b"\xff" * 16000
        inhoud = (b"RIFF" + struct.pack("<I", 0) + b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
                  + b"LIST" + struct.pack("<I", len(lijst)) + lijst + b"\0" + b"data" + struct.pack("<I", len(data))
                  + data)
        pad = self.bestand("b.wav", inhoud=inhoud)
        self.assertAlmostEqual(wav_duur_s(pad), 2.0)

    def test_geen_geldige_kop(self):
        pad = self.bestand("c.wav", inhoud=b"x" * 16000)
        self.assertIsNone(wav_duur_s(pad))
        self.assertEqual(max_duur_s(pad, 16000), 16.0)
        self.assertEqual(max_duur_s(self.bestand("d.mp3"), 4000), 4.0)


class ConfigTest(Basis):
    def ini(self, inhoud):
        for naam in ("whisper-cli", config.VAD_NAAM, "turbo.bin", "small.bin", "silero.bin"):
            self.bestand(naam, map_pad=self.basis)
        pad = os.path.join(self.basis, "spraaktekst.ini")
        with open(pad, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent(inhoud))
        return pad

    GOED = """
        [mappen]
        invoermap = invoer
        uitvoermap = uitvoer
        extensies = .WAV, mp3
        max_map_mb = 0,5
        [herkenning]
        whisper = whisper-cli
        model = turbo.bin   ; nauwkeurig
        snel_model =
        """

    def test_relatieve_paden_en_standaarden(self):
        cfg = config.laad(self.ini(self.GOED))
        self.assertEqual(cfg.invoermap, self.invoer)
        self.assertEqual(cfg.uitvoermap, self.uitvoer)
        self.assertEqual(cfg.extensies, (".wav", ".mp3"))
        self.assertEqual(cfg.max_map_bytes, 500_000)
        self.assertEqual(cfg.snel_model, cfg.model)
        self.assertEqual(cfg.model, os.path.join(self.basis, "turbo.bin"))
        self.assertEqual(cfg.statusbestand, os.path.join(self.uitvoer, config.STATUSNAAM))
        self.assertEqual(cfg.talen, ["nl", "en"])
        self.assertIsNone(cfg.vad)
        self.assertTrue(cfg.lage_prioriteit)

    def test_opdrachtregel_gaat_voor(self):
        ander = os.path.join(self.basis, "ander")
        os.mkdir(ander)
        cfg = config.laad(self.ini(self.GOED), invoermap=ander)
        self.assertEqual(cfg.invoermap, ander)

    def test_fouten(self):
        gevallen = {
            "invoermap = invoer\n": "uitvoermap is niet ingevuld",
            "invoermap = bestaat-niet\nuitvoermap = u\n": "bestaat niet",
            "invoermap = invoer\nuitvoermap = invoer\n": "verschillende mappen",
            "invoermap = invoer\nuitvoermap = u\nwacht_s = vijf\n": "geen geldig getal",
        }
        for mappen, melding in gevallen.items():
            with self.subTest(mappen=mappen):
                pad = self.ini("[mappen]\n" + mappen + "[herkenning]\nwhisper = whisper-cli\nmodel = turbo.bin\n")
                with self.assertRaisesRegex(ConfigFout, melding):
                    config.laad(pad)
        with self.assertRaisesRegex(ConfigFout, "vad_model"):
            config.laad(self.ini(self.GOED + "vad_model = ontbreekt.bin\n"))
        cfg = config.laad(self.ini(self.GOED + "vad_model = silero.bin\n"))
        self.assertEqual(cfg.vad, (os.path.join(self.basis, config.VAD_NAAM), os.path.join(self.basis, "silero.bin"), 0.2))
        with self.assertRaisesRegex(ConfigFout, "lage_prioriteit"):
            config.laad(self.ini(self.GOED + "lage_prioriteit = misschien\n"))
        with self.assertRaisesRegex(ConfigFout, "niet te lezen"):
            config.laad(os.path.join(self.basis, "geen.ini"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
