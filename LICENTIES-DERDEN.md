# Licenties van gebruikte onderdelen

Gecontroleerd op 2026-12-07 bij de bron (GitHub-licentie-API, LICENSE-bestanden en Hugging Face-modelkaarten). Alles is open source; er zit niets in met een gesloten of niet-commerciële licentie.

Deze repository bevat alleen eigen code (MIT, zie `LICENSE`). whisper.cpp en de modellen staan er niet in: de installatie haalt ze bij de bron op, met vaste versie en sha256-controle.

| Onderdeel | Versie / bron | Licentie | Hoe gebruikt |
|---|---|---|---|
| spraaktekst (deze code) | deze repository | MIT | – |
| Python standaardbibliotheek | python.org, ≥ 3.8 | PSF License | interpreter; geen andere Python-pakketten |
| whisper.cpp (`whisper-cli`, `whisper-vad-speech-segments`, `whisper.dll`, `ggml*.dll`) | ggml-org/whisper.cpp v1.8.3: Windows-build `whisper-bin-x64.zip` uit de GitHub-release; op Linux het Ubuntu-pakket `whisper.cpp` of gebouwd uit de broncode van dezelfde tag | MIT | apart programma, aangeroepen met opdrachtregelopties |
| ggml (in whisper.cpp) | idem | MIT | – |
| miniaudio (audio lezen in whisper-cli: mp3, wav, flac) | in whisper.cpp | public domain (Unlicense) of MIT-0, naar keuze | – |
| stb_vorbis (ogg lezen in whisper-cli) | in whisper.cpp | MIT of public domain, naar keuze | – |
| Whisper-modelgewichten (OpenAI) | openai/whisper | MIT ("Whisper's code and model weights are released under the MIT License") | – |
| `ggml-large-v3-turbo-q5_0.bin`, `ggml-small-q5_1.bin` | huggingface.co/ggerganov/whisper.cpp, commit 5359861 | MIT | spraakherkenning |
| Silero VAD | snakers4/silero-vad | MIT | – |
| `ggml-silero-v6.2.0.bin` | huggingface.co/ggml-org/whisper-vad, commit 9ffd54a | MIT | spraakdetectie vooraf |
| Bouwgereedschap Linux (g++, cmake, make) | Ubuntu-pakketten | GPL / BSD | alleen als er geen whisper.cpp-pakket is; niet meegeleverd |

`whisper-bin-x64.zip` bevat ook `SDL2.dll` (zlib-licentie) en andere voorbeeldprogramma's. `setup.ps1` neemt die niet over.

MIT vraagt alleen dat de copyrightmelding en de licentietekst meegaan als je de software zelf verder verspreidt. Dat speelt pas als je whisper.cpp of de modellen zelf doorgeeft, bijvoorbeeld met `-WhisperZip` of `-ModellenVan` op een pc zonder internet. Geef dan de LICENSE-bestanden van whisper.cpp en de modelkaarten mee.
