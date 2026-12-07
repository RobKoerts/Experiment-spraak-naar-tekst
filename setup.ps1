<#
.SYNOPSIS
    Installeert spraaktekst op Windows in deze map: whisper.cpp, de modellen en spraaktekst.ini.

.DESCRIPTION
    Downloadt een ingebouwde Python 3.14.10 (python.org), whisper.cpp 1.8.3 (officiële Windows-build van
    GitHub) en de modellen (Hugging Face), met vaste versies en sha256-controle. Alles komt in de map van
    dit script; er wordt niets in Windows geïnstalleerd, behalve bij -Taak (een geplande taak).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\setup.ps1 -Invoermap D:\opnames -Uitvoermap D:\teksten
#>
[CmdletBinding()]
param(
    # Map met opnames (wordt in spraaktekst.ini gezet).
    [string]$Invoermap,
    # Map voor de teksten (wordt in spraaktekst.ini gezet).
    [string]$Uitvoermap,
    # Welke modellen: beide (nauwkeurig + snel), turbo (alleen nauwkeurig) of small (alleen snel, 190 MB).
    [ValidateSet("beide", "turbo", "small")]
    [string]$Modellen = "beide",
    # Map waar de modelbestanden al staan (pc zonder internet).
    [string]$ModellenVan,
    # Pad naar een al gedownloade whisper-bin-x64.zip (pc zonder internet).
    [string]$WhisperZip,
    # Pad naar een al gedownloade python-3.14.10-embed-amd64.zip (pc zonder internet).
    [string]$PythonZip,
    # Een al geïnstalleerde Python (3.8 of nieuwer) gebruiken in plaats van de ingebouwde.
    [switch]$SysteemPython,
    # Geplande taak maken die spraaktekst bij aanmelden onzichtbaar start.
    [switch]$Taak,
    # Geplande taak weer verwijderen.
    [switch]$VerwijderTaak
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # anders is downloaden in Windows PowerShell 5.1 erg traag
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Root = $PSScriptRoot
$TaakNaam = "spraak-naar-tekst"
# Ingebouwde Python ("embeddable package"); sha256 zoals python.org die publiceert.
$PythonVersie = "3.14.10"
$PythonUrl = "https://www.python.org/ftp/python/$PythonVersie/python-$PythonVersie-embed-amd64.zip"
$PythonSha = "90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159"
$PythonPth = "python314._pth"
$WhisperUrl = "https://github.com/ggml-org/whisper.cpp/releases/download/v1.8.3/whisper-bin-x64.zip"
$WhisperSha = "d824b1e37599f882b396e73f1ee0bfd5d0529f700314c48311dcbd00b803321d"
# Alleen wat whisper-cli en de spraakdetectie nodig hebben.
$WhisperBestanden = @("whisper-cli.exe", "whisper-vad-speech-segments.exe", "whisper.dll", "ggml.dll",
                      "ggml-base.dll", "ggml-cpu.dll")
$ModelBron = "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1"
$VadBron = "https://huggingface.co/ggml-org/whisper-vad/resolve/9ffd54a1e1ee413ddf265af9913beaf518d1639b"
$Modelbestanden = @{
    "ggml-large-v3-turbo-q5_0.bin" = @{ Bron = $ModelBron; Sha = "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"; MB = 574 }
    "ggml-small-q5_1.bin"          = @{ Bron = $ModelBron; Sha = "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb"; MB = 190 }
    "ggml-silero-v6.2.0.bin"       = @{ Bron = $VadBron;   Sha = "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987"; MB = 1 }
}

function Write-Stap([string]$Tekst) { Write-Host "== $Tekst" -ForegroundColor Cyan }

function Stop-Met([string]$Tekst) {
    Write-Host "FOUT: $Tekst" -ForegroundColor Red
    exit 1
}

function Test-Sha([string]$Pad, [string]$Sha) {
    (Get-FileHash -Algorithm SHA256 -LiteralPath $Pad).Hash.ToLower() -eq $Sha
}

function Get-Bestand([string]$Url, [string]$Doel, [string]$Sha) {
    $deel = "$Doel.deel"
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $deel
    } catch {
        Remove-Item -LiteralPath $deel -ErrorAction SilentlyContinue
        Stop-Met "downloaden van $Url mislukt: $($_.Exception.Message)"
    }
    if (-not (Test-Sha $deel $Sha)) {
        Remove-Item -LiteralPath $deel
        Stop-Met "sha256 van $(Split-Path -Leaf $Doel) klopt niet; bestand niet gebruikt"
    }
    Move-Item -Force -LiteralPath $deel -Destination $Doel
}

function Install-IngebouwdePython([string]$Map) {
    $exe = Join-Path $Map "python.exe"
    if (Test-Path $exe) {
        Write-Host "Al aanwezig in $Map"
        return $exe
    }
    $zip = Join-Path $env:TEMP "spraaktekst-python-embed.zip"
    if ($PythonZip) {
        if (-not (Test-Sha $PythonZip $PythonSha)) { Stop-Met "sha256 van $PythonZip klopt niet (verwacht Python $PythonVersie)" }
        Copy-Item -LiteralPath $PythonZip -Destination $zip -Force
    } else {
        Write-Host "Downloaden van python.org (13 MB)"
        Get-Bestand $PythonUrl $zip $PythonSha
    }
    Expand-Archive -LiteralPath $zip -DestinationPath $Map -Force
    Remove-Item -LiteralPath $zip
    # De ingebouwde Python zoekt modules alleen in de paden uit het ._pth-bestand (relatief aan die map).
    # '..' is de map van dit script, waar het pakket spraaktekst staat.
    $pth = Join-Path $Map $PythonPth
    if (-not (Test-Path $pth)) { Stop-Met "$PythonPth ontbreekt in het Python-pakket" }
    Add-Content -LiteralPath $pth -Value ".." -Encoding Ascii
    Write-Host "Python $PythonVersie geïnstalleerd in $Map"
    return $exe
}

function Find-SysteemPython {
    foreach ($kandidaat in @(@("py", "-3"), @("python"))) {
        $exe = $kandidaat[0]
        if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { continue }
        $extra = @($kandidaat | Select-Object -Skip 1)
        $pad = & $exe @extra -c "import sys; print(sys.executable if sys.version_info >= (3, 8) else '')" 2>$null
        if ($LASTEXITCODE -eq 0 -and $pad) { return $pad.Trim() }
    }
    return $null
}

function Set-IniWaarde([string]$Pad, [string]$Sleutel, [string]$Waarde) {
    $regels = [IO.File]::ReadAllLines($Pad, [Text.Encoding]::UTF8)
    $gevonden = $false
    for ($i = 0; $i -lt $regels.Length; $i++) {
        if ($regels[$i] -match "^\s*$([regex]::Escape($Sleutel))\s*=") {
            $regels[$i] = "$Sleutel = $Waarde"
            $gevonden = $true
            break
        }
    }
    if (-not $gevonden) { Stop-Met "$Sleutel niet gevonden in $Pad" }
    [IO.File]::WriteAllLines($Pad, $regels, (New-Object Text.UTF8Encoding($false)))
}

if ($VerwijderTaak) {
    if (Get-ScheduledTask -TaskName $TaakNaam -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $TaakNaam -ErrorAction SilentlyContinue
        Unregister-ScheduledTask -TaskName $TaakNaam -Confirm:$false
        Write-Host "Geplande taak $TaakNaam verwijderd."
    } else {
        Write-Host "Geplande taak $TaakNaam bestaat niet."
    }
    exit 0
}

Write-Stap "Python"
$pythonMap = Join-Path $Root "python"
if ($SysteemPython) {
    $python = Find-SysteemPython
    if (-not $python) { Stop-Met "geen geïnstalleerde Python 3.8 of nieuwer gevonden; laat -SysteemPython weg voor de ingebouwde" }
    Write-Host "Gevonden: $python"
    if (Test-Path (Join-Path $pythonMap "python.exe")) {
        Write-Host "Let op: start.cmd gebruikt de ingebouwde Python in $pythonMap zolang die map bestaat" -ForegroundColor Yellow
    }
} else {
    $python = Install-IngebouwdePython $pythonMap
}

Write-Stap "whisper.cpp 1.8.3"
$whisperMap = Join-Path $Root "whisper"
if (Test-Path (Join-Path $whisperMap "whisper-cli.exe")) {
    Write-Host "Al aanwezig in $whisperMap"
} else {
    $zip = Join-Path $env:TEMP "spraaktekst-whisper-bin-x64.zip"
    if ($WhisperZip) {
        if (-not (Test-Sha $WhisperZip $WhisperSha)) { Stop-Met "sha256 van $WhisperZip klopt niet (verwacht versie 1.8.3)" }
        Copy-Item -LiteralPath $WhisperZip -Destination $zip -Force
    } else {
        Write-Host "Downloaden van github.com (4 MB)"
        Get-Bestand $WhisperUrl $zip $WhisperSha
    }
    $uitpak = Join-Path $env:TEMP "spraaktekst-whisper-uitpak"
    Remove-Item -Recurse -Force -LiteralPath $uitpak -ErrorAction SilentlyContinue
    Expand-Archive -LiteralPath $zip -DestinationPath $uitpak
    New-Item -ItemType Directory -Force -Path $whisperMap | Out-Null
    foreach ($naam in $WhisperBestanden) {
        Copy-Item -LiteralPath (Join-Path $uitpak "Release\$naam") -Destination $whisperMap
    }
    Remove-Item -Recurse -Force -LiteralPath $uitpak, $zip
    Write-Host "Geïnstalleerd in $whisperMap"
}
# whisper.cpp is gebouwd met Visual C++ en heeft de runtime (MSVCP140, VCRUNTIME140, VCOMP140) nodig.
# Die zit niet standaard in Windows. Ontbreekt een DLL, dan eindigt het programma met STATUS_DLL_NOT_FOUND.
# whisper schrijft de hulptekst naar stderr; Windows PowerShell 5.1 maakt daar bij "Stop" een fout van.
$ErrorActionPreference = "Continue"
& (Join-Path $whisperMap "whisper-cli.exe") --help 2>&1 | Out-Null
$whisperCode = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($whisperCode -eq -1073741515) {
    Stop-Met ("whisper-cli.exe start niet omdat een DLL ontbreekt, meestal de Microsoft Visual C++ Redistributable (x64). " +
              "Installeer die (beheerdersrechten nodig) van https://aka.ms/vs/17/release/vc_redist.x64.exe " +
              "of met: winget install -e --id Microsoft.VCRedist.2015+.x64 ; en voer setup.ps1 opnieuw uit. " +
              "Helpt dat niet, verwijder dan de map $whisperMap en voer setup.ps1 opnieuw uit.")
}

Write-Stap "Modellen"
$nodig = @("ggml-silero-v6.2.0.bin")
if ($Modellen -ne "small") { $nodig += "ggml-large-v3-turbo-q5_0.bin" }
if ($Modellen -ne "turbo") { $nodig += "ggml-small-q5_1.bin" }
$modelMap = Join-Path $Root "modellen"
New-Item -ItemType Directory -Force -Path $modelMap | Out-Null
foreach ($naam in $nodig) {
    $info = $Modelbestanden[$naam]
    $doel = Join-Path $modelMap $naam
    if ((Test-Path $doel) -and (Test-Sha $doel $info.Sha)) {
        Write-Host "$naam is al aanwezig"
    } elseif ($ModellenVan) {
        $bron = Join-Path $ModellenVan $naam
        if (-not (Test-Path $bron)) { Stop-Met "$bron ontbreekt" }
        if (-not (Test-Sha $bron $info.Sha)) { Stop-Met "sha256 van $bron klopt niet" }
        Copy-Item -LiteralPath $bron -Destination $doel -Force
        Write-Host "$naam gekopieerd"
    } else {
        Write-Host "$naam downloaden ($($info.MB) MB)"
        Get-Bestand "$($info.Bron)/$naam" $doel $info.Sha
    }
}

Write-Stap "spraaktekst.ini"
$ini = Join-Path $Root "spraaktekst.ini"
if (Test-Path $ini) {
    Write-Host "Bestaat al; alleen opgegeven mappen worden aangepast"
} else {
    Copy-Item -LiteralPath (Join-Path $Root "spraaktekst.voorbeeld.ini") -Destination $ini
    switch ($Modellen) {
        "turbo" { Set-IniWaarde $ini "snel_model" "" }
        "small" { Set-IniWaarde $ini "model" "modellen/ggml-small-q5_1.bin"; Set-IniWaarde $ini "snel_model" "" }
    }
    Set-IniWaarde $ini "threads" ([Math]::Max(1, [Math]::Min(4, [Environment]::ProcessorCount - 1)))
    Write-Host "Aangemaakt: $ini"
}
if ($Invoermap) { Set-IniWaarde $ini "invoermap" $Invoermap }
if ($Uitvoermap) { Set-IniWaarde $ini "uitvoermap" $Uitvoermap }

if ($Taak) {
    Write-Stap "Geplande taak"
    $pythonw = Join-Path (Split-Path -Parent $python) "pythonw.exe"
    if (-not (Test-Path $pythonw)) { Stop-Met "$pythonw niet gevonden" }
    if (-not (Select-String -Path $ini -Pattern "^\s*logbestand\s*=\s*\S" -Quiet)) {
        Set-IniWaarde $ini "logbestand" "log/spraaktekst.log"   # zonder venster is het log de enige uitvoer
    }
    $actie = New-ScheduledTaskAction -Execute $pythonw -Argument "-m spraaktekst --config `"$ini`"" -WorkingDirectory $Root
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
    $instellingen = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 `
        -RestartInterval (New-TimeSpan -Minutes 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $TaakNaam -Action $actie -Trigger $trigger -Settings $instellingen `
        -Description "Zet opnames om in tekst (spraaktekst)" -Force | Out-Null
    Write-Host "Geplande taak $TaakNaam gemaakt; start bij aanmelden. Nu starten: Start-ScheduledTask $TaakNaam"
}

Write-Stap "Controle"
Push-Location $Root
try {
    & $python -m spraaktekst --config $ini --controleer
    $code = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($code -ne 0) {
    Write-Host "Vul de ontbrekende instellingen in $ini in en controleer opnieuw met: start.cmd --controleer" -ForegroundColor Yellow
    exit $code
}
Write-Host "Klaar. Starten: start.cmd (stoppen met Ctrl+C), of eenmalig: start.cmd --eenmalig" -ForegroundColor Green
