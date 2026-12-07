# Licenties van gebruikte onderdelen

Gecontroleerd op 2026-12-07 bij de bron (GitHub-licentie-API, LICENSE-bestanden en Hugging Face-modelkaarten). Alle onderdelen zijn open source, met één uitzondering op Windows: de Microsoft Visual C++-runtime (zie onder de tabel). Er zit niets in met een niet-commerciële licentie.

Deze repository bevat alleen eigen code (MIT, zie `LICENSE`). Python, whisper.cpp en de modellen staan er niet in: de installatie haalt ze bij de bron op, met vaste versie en sha256-controle.

| Onderdeel | Versie / bron | Licentie | Hoe gebruikt |
|---|---|---|---|
| spraaktekst (deze code) | deze repository | MIT | – |
| Python met standaardbibliotheek | Windows: ingebouwd pakket 3.14.10 van python.org (`python-3.14.10-embed-amd64.zip`); Linux: de Python van het systeem, ≥ 3.8 | PSF License (het pakket bevat ook o.a. OpenSSL, Apache-2.0; libffi, MIT; zlib; bzip2; xz/liblzma; SQLite, public domain; zie `LICENSE.txt` in het pakket) | interpreter; geen andere Python-pakketten |
| whisper.cpp (`whisper-cli`, `whisper-vad-speech-segments`, `whisper.dll`, `ggml*.dll`) | ggml-org/whisper.cpp v1.8.3: Windows-build `whisper-bin-x64.zip` uit de GitHub-release; op Linux het Ubuntu-pakket `whisper.cpp` of gebouwd uit de broncode van dezelfde tag | MIT | apart programma, aangeroepen met opdrachtregelopties |
| ggml (in whisper.cpp) | idem | MIT | – |
| miniaudio (audio lezen in whisper-cli: mp3, wav, flac) | in whisper.cpp | public domain (Unlicense) of MIT-0, naar keuze | – |
| stb_vorbis (ogg lezen in whisper-cli) | in whisper.cpp | MIT of public domain, naar keuze | – |
| Whisper-modelgewichten (OpenAI) | openai/whisper | MIT ("Whisper's code and model weights are released under the MIT License") | – |
| `ggml-large-v3-turbo-q5_0.bin`, `ggml-small-q5_1.bin` | huggingface.co/ggerganov/whisper.cpp, commit 5359861 | MIT | spraakherkenning |
| Silero VAD | snakers4/silero-vad | MIT | – |
| `ggml-silero-v6.2.0.bin` | huggingface.co/ggml-org/whisper-vad, commit 9ffd54a | MIT | spraakdetectie vooraf |
| Bouwgereedschap Linux (g++, cmake, make) | Ubuntu-pakketten | GPL / BSD | alleen als er geen whisper.cpp-pakket is; niet meegeleverd |

**Uitzondering: de Microsoft Visual C++-runtime.** De Windows-builds van Python en whisper.cpp zijn gemaakt met Visual C++ en gebruiken de runtime van Microsoft (`vcruntime140.dll`, `msvcp140.dll`, `vcomp140.dll`). Die runtime is geen open source, maar gratis en vrij te verspreiden onder de voorwaarden van Microsoft ("Distributable Code"; zie het blok *Additional Conditions for this Windows binary build* in `LICENSE.txt` van het Python-pakket).
- Het Python-pakket levert `vcruntime140.dll` zelf mee.
- whisper.cpp gebruikt de Visual C++ Redistributable die op de pc geïnstalleerd is. Die installeert de gebruiker zelf; deze tool verspreidt hem niet.
- Op Linux speelt dit niet: daar is alles gebouwd met open-source compilers en bibliotheken (gcc, glibc, libstdc++, libgomp).

`whisper-bin-x64.zip` bevat ook `SDL2.dll` (zlib-licentie) en andere voorbeeldprogramma's. `setup.ps1` neemt die niet over.

MIT vraagt alleen dat de copyrightmelding en de licentietekst meegaan als je de software zelf verder verspreidt. Dat speelt pas als je whisper.cpp of de modellen zelf doorgeeft, bijvoorbeeld met `-PythonZip`, `-WhisperZip` of `-ModellenVan` op een pc zonder internet. Geef dan de LICENSE-bestanden van whisper.cpp en de modelkaarten mee. Bij Python zit `LICENSE.txt` al in het pakket.
