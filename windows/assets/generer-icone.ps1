<#
  Fabrique ramwatch.ico (16 à 256 px) et ramwatch-256.png à partir des deux dessins :
  - ramwatch-petit.svg pour 16, 20 et 24 px (hibou simplifié, lisible à cette taille) ;
  - ramwatch.svg au-delà ;
  - ramwatch-sans-fond.svg pour ramwatch-menu.png (menu de la grande fenêtre).
  À relancer après chaque retouche d'un SVG, puis recompiler (construire.cmd).

  Le SVG est rendu par Edge sans fenêtre (fond transparent, 512 px), puis réduit à
  chaque taille. Le .ico contient des images classiques (DIB 32 bits) jusqu'à 48 px,
  lues partout, et des PNG au-delà, plus légers.
  Usage : powershell -File generer-icone.ps1 [-Planche chemin.png]
#>
param([string]$Planche)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing

$TAILLES = 16, 20, 24, 32, 40, 48, 64, 128, 256
$TAILLE_MAX_SIMPLIFIEE = 24
$TAILLE_MIN_PNG = 64
$RENDU = 512

$edge = "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe"
if (-not (Test-Path $edge)) { throw 'Microsoft Edge introuvable : il sert à rendre les SVG.' }
$temporaire = Join-Path $env:TEMP 'ramwatch-icone'
New-Item -ItemType Directory -Force $temporaire | Out-Null

function Rendre-Svg([string]$nom) {
    $html = Join-Path $temporaire "$nom.html"
    $svg = (Join-Path $PSScriptRoot "$nom.svg").Replace('\', '/')
    Set-Content $html "<html><body style='margin:0;background:transparent'><img src='file:///$svg' style='width:${RENDU}px;height:${RENDU}px;display:block'></body></html>" -Encoding UTF8
    $png = Join-Path $temporaire "$nom.png"
    Remove-Item -LiteralPath $png -ErrorAction SilentlyContinue  # une image d'un rendu précédent ne doit pas passer pour la nouvelle
    # Profil Edge dédié : un Edge sans fenêtre resté ouvert sur le profil courant bloquerait le rendu.
    $p = Start-Process $edge -PassThru -WindowStyle Hidden -ArgumentList '--headless=new', '--disable-gpu',
        "--user-data-dir=$temporaire\profil", '--hide-scrollbars', '--default-background-color=00000000',
        "--window-size=$RENDU,$RENDU", "--screenshot=$png", "file:///$($html.Replace('\', '/'))"
    if (-not $p.WaitForExit(30000)) { $p.Kill(); throw "Edge n'a pas rendu $nom.svg en 30 s." }
    # Le processus lancé rend la main avant que son processus fils ait fini d'écrire l'image :
    # on attend qu'elle existe et se laisse ouvrir (première exécution de la 0.9.0, lecture trop tôt).
    for ($i = 0; $i -lt 60; $i++) {
        try { if (Test-Path $png) { [IO.File]::OpenRead($png).Dispose(); return $png } } catch [IO.IOException] { }
        Start-Sleep -Milliseconds 500
    }
    throw "Edge n'a pas écrit l'image de $nom.svg."
    return $png
}

function Reduire([string]$png, [int]$taille) {
    $source = [Drawing.Image]::FromFile($png)
    $image = New-Object Drawing.Bitmap $taille, $taille, ([Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [Drawing.Graphics]::FromImage($image)
    $g.InterpolationMode = 'HighQualityBicubic'; $g.PixelOffsetMode = 'HighQuality'
    $g.DrawImage($source, 0, 0, $taille, $taille)
    $g.Dispose(); $source.Dispose()
    return $image
}

# Image DIB 32 bits : en-tête BITMAPINFOHEADER (hauteur doublée, convention du .ico pour
# le masque), pixels de bas en haut en BGRA, puis masque ET vide (l'alpha suffit).
function En-Dib([Drawing.Bitmap]$image) {
    $t = $image.Width
    $flux = New-Object IO.MemoryStream; $w = New-Object IO.BinaryWriter $flux
    $w.Write([int]40); $w.Write([int]$t); $w.Write([int]($t * 2)); $w.Write([int16]1); $w.Write([int16]32)
    foreach ($zero in 1..6) { $w.Write([int]0) }
    for ($y = $t - 1; $y -ge 0; $y--) {
        for ($x = 0; $x -lt $t; $x++) {
            $c = $image.GetPixel($x, $y)
            $w.Write([byte]$c.B); $w.Write([byte]$c.G); $w.Write([byte]$c.R); $w.Write([byte]$c.A)
        }
    }
    $w.Write((New-Object byte[] ([Math]::Ceiling($t / 32) * 4 * $t)))
    $w.Flush()
    return $flux.ToArray()
}

$pngPetit = Rendre-Svg 'ramwatch-petit'
$pngGrand = Rendre-Svg 'ramwatch'

$images = @{}
$entrees = @()
foreach ($t in $TAILLES) {
    $image = Reduire $(if ($t -le $TAILLE_MAX_SIMPLIFIEE) { $pngPetit } else { $pngGrand }) $t
    if ($t -ge $TAILLE_MIN_PNG) {
        $flux = New-Object IO.MemoryStream; $image.Save($flux, [Drawing.Imaging.ImageFormat]::Png); $donnees = $flux.ToArray()
    } else { $donnees = En-Dib $image }
    $images[$t] = $image
    $entrees += , @($t, $donnees)
}

# En-tête ICONDIR, puis une entrée de 16 octets par image, puis les images.
$flux = New-Object IO.MemoryStream; $w = New-Object IO.BinaryWriter $flux
$w.Write([int16]0); $w.Write([int16]1); $w.Write([int16]$entrees.Count)
$decalage = 6 + 16 * $entrees.Count
foreach ($e in $entrees) {
    $cote = if ($e[0] -ge 256) { 0 } else { $e[0] }   # 0 signifie 256 dans un .ico
    $w.Write([byte]$cote); $w.Write([byte]$cote); $w.Write([byte]0); $w.Write([byte]0)
    $w.Write([int16]1); $w.Write([int16]32); $w.Write([int]$e[1].Length); $w.Write([int]$decalage)
    $decalage += $e[1].Length
}
foreach ($e in $entrees) { $w.Write([byte[]]$e[1]) }
$w.Flush()
[IO.File]::WriteAllBytes((Join-Path $PSScriptRoot 'ramwatch.ico'), $flux.ToArray())
$images[256].Save((Join-Path $PSScriptRoot 'ramwatch-256.png'))
# Logo sans tuile du menu de la grande fenêtre (0.9.0), embarqué dans l'exe par construire.cmd.
$menu = Reduire (Rendre-Svg 'ramwatch-sans-fond') 128
$menu.Save((Join-Path $PSScriptRoot 'ramwatch-menu.png'))
Write-Host "OK : ramwatch.ico ($($entrees.Count) tailles), ramwatch-256.png et ramwatch-menu.png"

# Planche de contrôle facultative : toutes les tailles sur fond sombre et clair, plus 16 et 24 px agrandis.
if ($Planche) {
    $pl = New-Object Drawing.Bitmap 760, 300; $g = [Drawing.Graphics]::FromImage($pl)
    $g.Clear([Drawing.Color]::FromArgb(32, 32, 32)); $g.FillRectangle([Drawing.Brushes]::WhiteSmoke, 0, 150, 760, 150)
    $x = 10
    foreach ($t in $TAILLES | Where-Object { $_ -le 128 }) { $g.DrawImage($images[$t], $x, 10, $t, $t); $g.DrawImage($images[$t], $x, 160, $t, $t); $x += $t + 14 }
    $g.InterpolationMode = 'NearestNeighbor'
    foreach ($k in @(@(16, 560), @(24, 640))) { $g.DrawImage($images[$k[0]], $k[1], 10, 64, 64); $g.DrawImage($images[$k[0]], $k[1], 160, 64, 64) }
    $pl.Save($Planche)
}
