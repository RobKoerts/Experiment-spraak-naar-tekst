#!/usr/bin/env bash
# Installeert spraaktekst op Linux als systemd-dienst.
#
#   sudo bash install.sh [installeer|verwijder|status] [opties]
#
#   --invoermap <map>       map met opnames (in spraaktekst.ini)
#   --uitvoermap <map>      map voor de teksten (in spraaktekst.ini; wordt aangemaakt)
#   --gebruiker <naam>      gebruiker waaronder de dienst draait (standaard: wie sudo aanroept)
#   --modellen <keuze>      beide (standaard), turbo of small
#   --modellen-van <map>    modelbestanden uit deze map i.p.v. downloaden (server zonder internet)
#   --alles                 bij verwijder: ook modellen, whisper en configuratie weg (teksten blijven)
set -euo pipefail

PROGRAMMA=/opt/spraaktekst
CONFIGMAP=/etc/spraaktekst
INI=$CONFIGMAP/spraaktekst.ini
UNIT=/etc/systemd/system/spraaktekst.service
WHISPER_MAP=$PROGRAMMA/whisper
MODELMAP=$PROGRAMMA/modellen
BRONMAP="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

WHISPER_VERSIE=1.8.3
WHISPER_SHA=870ba21409cdf66697dc4db15ebdb13bc67037d76c7cc63756c81471d8f1731a
WHISPER_BRON="https://codeload.github.com/ggml-org/whisper.cpp/tar.gz/refs/tags/v$WHISPER_VERSIE"
MODEL_BRON="https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1"
VAD_BRON="https://huggingface.co/ggml-org/whisper-vad/resolve/9ffd54a1e1ee413ddf265af9913beaf518d1639b"
declare -A MODEL_SHA=(
    [ggml-large-v3-turbo-q5_0.bin]=394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2
    [ggml-small-q5_1.bin]=ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb
    [ggml-silero-v6.2.0.bin]=2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987
)

ACTIE=installeer
INVOERMAP=""
UITVOERMAP=""
GEBRUIKER="${SUDO_USER:-}"
MODELLEN=beide
MODELLEN_VAN=""
ALLES=0

info() { echo "== $*"; }
fout() { echo "FOUT: $*" >&2; exit 1; }

lees_opties() {
    if [ $# -gt 0 ] && [[ "$1" != --* ]]; then
        ACTIE="$1"
        shift
    fi
    while [ $# -gt 0 ]; do
        case "$1" in
            --invoermap) INVOERMAP="${2:?--invoermap vraagt een map}"; shift 2 ;;
            --uitvoermap) UITVOERMAP="${2:?--uitvoermap vraagt een map}"; shift 2 ;;
            --gebruiker) GEBRUIKER="${2:?--gebruiker vraagt een naam}"; shift 2 ;;
            --modellen) MODELLEN="${2:?--modellen vraagt beide, turbo of small}"; shift 2 ;;
            --modellen-van) MODELLEN_VAN="${2:?--modellen-van vraagt een map}"; shift 2 ;;
            --alles) ALLES=1; shift ;;
            *) fout "onbekende optie: $1 (zie het begin van dit script)" ;;
        esac
    done
    case "$MODELLEN" in beide|turbo|small) ;; *) fout "--modellen moet beide, turbo of small zijn" ;; esac
    case "$ACTIE" in installeer|verwijder|status) ;; *) fout "onbekende actie: $ACTIE" ;; esac
}

installeer_pakketten() {
    command -v apt-get >/dev/null || fout "apt-get niet beschikbaar; installeer handmatig: $*"
    apt-get install -y --no-install-recommends "$@" && return
    apt-get update && apt-get install -y --no-install-recommends "$@" || fout "installeren van $* mislukt"
}

download() {
    if command -v curl >/dev/null; then
        curl -fsSL --retry 3 -o "$2" "$1"
    else
        python3 -c 'import shutil, sys, urllib.request
with urllib.request.urlopen(sys.argv[1], timeout=60) as bron, open(sys.argv[2], "wb") as doel:
    shutil.copyfileobj(bron, doel, 1 << 20)' "$1" "$2"
    fi
}

sha_klopt() { echo "$1  $2" | sha256sum --check --status 2>/dev/null; }

controleer_basis() {
    [ "$(id -u)" -eq 0 ] || fout "voer dit script uit met sudo"
    command -v systemctl >/dev/null || fout "systemd niet gevonden"
    command -v python3 >/dev/null || fout "python3 niet gevonden; installeer het eerst"
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || fout "python3 is ouder dan 3.8"
    [ -n "$GEBRUIKER" ] || fout "geef de gebruiker voor de dienst op met --gebruiker"
    [ "$GEBRUIKER" != root ] || fout "de dienst draait niet als root; geef een gewone gebruiker op met --gebruiker"
    id "$GEBRUIKER" >/dev/null 2>&1 || fout "gebruiker $GEBRUIKER bestaat niet"
}

bouw_whisper() {
    local gereedschap=() werk
    command -v g++ >/dev/null || gereedschap+=(g++)
    command -v cmake >/dev/null || gereedschap+=(cmake)
    command -v make >/dev/null || gereedschap+=(make)
    [ ${#gereedschap[@]} -eq 0 ] || installeer_pakketten "${gereedschap[@]}"
    werk="$(mktemp -d /var/tmp/spraaktekst-bouw.XXXXXX)"
    info "whisper.cpp $WHISPER_VERSIE downloaden van github.com en bouwen (enkele minuten)"
    download "$WHISPER_BRON" "$werk/bron.tar.gz" || { rm -rf "$werk"; fout "downloaden van whisper.cpp mislukt"; }
    sha_klopt "$WHISPER_SHA" "$werk/bron.tar.gz" || { rm -rf "$werk"; fout "sha256 van de whisper.cpp-broncode klopt niet"; }
    chown -R "$GEBRUIKER" "$werk"
    # Bouwen zonder rootrechten en met lage prioriteit.
    if ! runuser -u "$GEBRUIKER" -- nice -n 19 sh -c '
        cd "$1" && tar -xzf bron.tar.gz && mkdir bouw && cd bouw &&
        cmake "../whisper.cpp-$2" -DCMAKE_BUILD_TYPE=Release -DBUILD_SHARED_LIBS=OFF -DWHISPER_BUILD_TESTS=OFF \
              -DWHISPER_BUILD_SERVER=OFF -DWHISPER_SDL2=OFF &&
        make -j"$(nproc)" whisper-cli whisper-vad-speech-segments' sh "$werk" "$WHISPER_VERSIE" > "$werk.log" 2>&1; then
        tail -20 "$werk.log"
        rm -rf "$werk"
        fout "bouwen van whisper.cpp mislukt; volledige log: $werk.log"
    fi
    install -d -m 0755 "$WHISPER_MAP"
    install -m 0755 "$werk/bouw/bin/whisper-cli" "$werk/bouw/bin/whisper-vad-speech-segments" "$WHISPER_MAP/"
    rm -rf "$werk" "$werk.log"
}

installeer_whisper() {
    if [ -x "$WHISPER_MAP/whisper-cli" ] || [ -x /usr/bin/whisper-cli ]; then
        info "whisper.cpp is al aanwezig"
        return
    fi
    local kandidaat
    kandidaat="$(apt-cache policy whisper.cpp 2>/dev/null | sed -n 's/^ *Candidate: *//p')"
    if [ -n "$kandidaat" ] && [ "$kandidaat" != "(none)" ]; then
        info "whisper.cpp $kandidaat installeren uit de pakketbron"
        installeer_pakketten whisper.cpp
        [ -x /usr/bin/whisper-cli ] || fout "/usr/bin/whisper-cli ontbreekt na installatie van whisper.cpp"
    else
        bouw_whisper
    fi
}

installeer_model() {
    local naam="$1" bron="$2" doel="$MODELMAP/$1"
    if [ -f "$doel" ] && sha_klopt "${MODEL_SHA[$naam]}" "$doel"; then
        info "$naam is al aanwezig"
        return
    fi
    if [ -n "$MODELLEN_VAN" ]; then
        [ -f "$MODELLEN_VAN/$naam" ] || fout "$MODELLEN_VAN/$naam ontbreekt"
        cp "$MODELLEN_VAN/$naam" "$doel.deel"
    else
        info "$naam downloaden"
        download "$bron/$naam" "$doel.deel" || { rm -f "$doel.deel"; fout "downloaden van $naam mislukt"; }
    fi
    sha_klopt "${MODEL_SHA[$naam]}" "$doel.deel" || { rm -f "$doel.deel"; fout "sha256 van $naam klopt niet"; }
    chmod 0644 "$doel.deel"
    mv "$doel.deel" "$doel"
}

zet_ini() {
    # zet_ini <sleutel> <waarde>: vervangt de regel 'sleutel = ...' in spraaktekst.ini
    local waarde="${2//\\/\\\\}"
    waarde="${waarde//|/\\|}"
    waarde="${waarde//&/\\&}"
    grep -q "^$1 *=" "$INI" || fout "$1 niet gevonden in $INI"
    sed -i "s|^$1 *=.*|$1 = $waarde|" "$INI"
}

maak_config() {
    install -d -m 0755 "$CONFIGMAP"
    if [ -f "$INI" ]; then
        info "$INI bestaat al; alleen opgegeven mappen worden aangepast"
    else
        install -m 0644 "$BRONMAP/spraaktekst.voorbeeld.ini" "$INI"
        sed -i "s|= modellen/|= $MODELMAP/|" "$INI"
        case "$MODELLEN" in
            turbo) zet_ini snel_model "" ;;
            small) zet_ini model "$MODELMAP/ggml-small-q5_1.bin"; zet_ini snel_model "" ;;
        esac
        local cores=$(( $(nproc) - 1 ))
        [ "$cores" -ge 1 ] || cores=1
        [ "$cores" -le 4 ] || cores=4
        zet_ini threads "$cores"
        info "$INI aangemaakt"
    fi
    [ -z "$INVOERMAP" ] || zet_ini invoermap "$(realpath -m "$INVOERMAP")"
    if [ -n "$UITVOERMAP" ]; then
        UITVOERMAP="$(realpath -m "$UITVOERMAP")"
        zet_ini uitvoermap "$UITVOERMAP"
        if [ ! -d "$UITVOERMAP" ]; then
            install -d -m 0755 -o "$GEBRUIKER" "$UITVOERMAP"
            info "uitvoermap $UITVOERMAP aangemaakt voor $GEBRUIKER"
        fi
    fi
}

maak_unit() {
    cat > "$UNIT" <<EOF
[Unit]
Description=spraaktekst: zet opnames lokaal om in tekst
After=local-fs.target

[Service]
Type=simple
User=$GEBRUIKER
Environment=PYTHONPATH=$PROGRAMMA
ExecStart=/usr/bin/env python3 -B -m spraaktekst --config $INI
Restart=on-failure
RestartSec=10s
# Code 2 = fout in de instellingen; opnieuw starten helpt dan niet.
RestartPreventExitStatus=2
TimeoutStopSec=15s
# Herkennen gebruikt alleen rekentijd die andere programma's overlaten.
Nice=19
CPUSchedulingPolicy=idle
IOSchedulingClass=idle
MemoryMax=2G
# Volledig lokaal: geen netwerk en geen extra rechten.
PrivateNetwork=yes
RestrictAddressFamilies=AF_UNIX
CapabilityBoundingSet=
NoNewPrivileges=yes
ProtectSystem=full
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
EOF
    systemctl daemon-reload
}

installeer() {
    controleer_basis
    info "whisper.cpp"
    installeer_whisper
    info "Programma naar $PROGRAMMA"
    install -d -m 0755 "$PROGRAMMA/spraaktekst" "$MODELMAP"
    install -m 0644 "$BRONMAP"/spraaktekst/*.py "$PROGRAMMA/spraaktekst/"
    install -m 0644 "$BRONMAP/spraaktekst.voorbeeld.ini" "$PROGRAMMA/"
    info "Modellen"
    installeer_model ggml-silero-v6.2.0.bin "$VAD_BRON"
    [ "$MODELLEN" = small ] || installeer_model ggml-large-v3-turbo-q5_0.bin "$MODEL_BRON"
    [ "$MODELLEN" = turbo ] || installeer_model ggml-small-q5_1.bin "$MODEL_BRON"
    info "Instellingen"
    maak_config
    maak_unit
    info "Controle"
    if ! runuser -u "$GEBRUIKER" -- env PYTHONPATH="$PROGRAMMA" python3 -B -m spraaktekst --config "$INI" --controleer; then
        echo "De dienst is geïnstalleerd maar niet gestart. Vul $INI aan en start met:"
        echo "  sudo systemctl enable --now spraaktekst"
        echo "Let op: $GEBRUIKER moet de invoermap kunnen lezen en in de uitvoermap kunnen schrijven."
        exit 0
    fi
    systemctl enable spraaktekst >/dev/null
    systemctl restart spraaktekst
    info "Dienst spraaktekst draait als $GEBRUIKER. Log: journalctl -u spraaktekst -f"
}

verwijder() {
    [ "$(id -u)" -eq 0 ] || fout "voer dit script uit met sudo"
    systemctl disable --now spraaktekst 2>/dev/null || true
    rm -f "$UNIT"
    systemctl daemon-reload
    rm -rf "$PROGRAMMA/spraaktekst" "$PROGRAMMA/spraaktekst.voorbeeld.ini"
    if [ "$ALLES" -eq 1 ]; then
        rm -rf "$PROGRAMMA" "$CONFIGMAP"
        info "spraaktekst verwijderd, met modellen, zelf gebouwde whisper en configuratie (teksten blijven staan)"
    else
        info "spraaktekst verwijderd; modellen, whisper en $INI staan er nog (weg met --alles)"
    fi
}

status() {
    systemctl --no-pager status spraaktekst || true
    journalctl -u spraaktekst -n 20 --no-pager || true
}

lees_opties "$@"
"$ACTIE"
