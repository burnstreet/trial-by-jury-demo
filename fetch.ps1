# Downloads the open sources of this demo into sources/ (not tracked). Run: ./fetch.ps1
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$root = $PSScriptRoot
New-Item -ItemType Directory -Force "$root/sources/audio/Musik", "$root/sources/text" | Out-Null

function Get-Source($url, $out) {
  if (Test-Path $out) { return }
  Invoke-WebRequest $url -OutFile "$out.part"
  Move-Item "$out.part" $out
}

# Recording, 1949 D'Oyly Carte, transfer by F. Reeder, CC BY-NC-SA 3.0 (archive.org)
$id = 'GILBERTSULLIVANTrialByJury1949-NEWTRANSFER'
$files = (Invoke-RestMethod "https://archive.org/metadata/$id").files | Where-Object format -eq 'VBR MP3' | Sort-Object name
if (-not $files) { throw "no MP3 files in archive.org item $id" }
$i = 0
foreach ($f in $files) {
  $i++
  $title = ($f.name -replace '^\d+\.', '' -replace '\.mp3$', '') -replace '[^\w .-]', ''
  Get-Source "https://archive.org/download/$id/$([uri]::EscapeDataString($f.name))" ('{0}/sources/audio/Musik/{1:00} {2}.mp3' -f $root, $i, $title)
}

# Vocal score by Paul Howarth, CC BY-SA 4.0 (gsarchive.net asks not to mirror the PDFs, so they stay untracked)
foreach ($n in '00', '01', '01a', '02', '03', '04', '05', '06', '07', '08', '09', '10', '11', '12', '13', '14') {
  Get-Source "https://gsarchive.net/trial/score_pdf/tbj_$n.pdf" "$root/sources/text/tbj_$n.pdf"
}
