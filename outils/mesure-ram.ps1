<#
  RamWatch : relevé de l'usage réel de la mémoire sur une journée.

  Mode mesure (par défaut) : toutes les N minutes, écrit l'état global de la
  mémoire dans systeme.csv et les processus les plus gourmands dans processus.csv.
  Mode rapport (-Rapport) : relit ces deux fichiers et affiche un diagnostic
  (pic de commit, mémoire disponible minimale, processus qui grossissent sans arrêt).

  Compatible Windows PowerShell 5.1. Aucune élévation requise.
  Les compteurs passent par les classes WMI (noms anglais fixes) plutôt que par
  Get-Counter, dont les chemins sont traduits sur un Windows français.
#>
param(
    [int]$IntervalleMinutes = 5,
    [double]$DureeHeures = 10,
    [string]$Dossier = (Join-Path $PSScriptRoot 'releves'),
    [switch]$Rapport
)

$ErrorActionPreference = 'Stop'

$NB_PROCESSUS_RELEVES = 15     # assez pour attraper une fuite sans gonfler le CSV
$SEUIL_FUITE_MO       = 300    # croissance en dessous de laquelle on ne parle pas de fuite
$PART_HAUSSE_FUITE    = 0.7    # part des relevés en hausse pour parler de croissance continue
$MO = 1MB

$cheminSysteme   = Join-Path $Dossier 'systeme.csv'
$cheminProcessus = Join-Path $Dossier 'processus.csv'

# --- Relevés ---------------------------------------------------------------

function Get-EtatMemoire {
    <# Renvoie un objet avec l'état global de la mémoire, en Mo. #>
    $os  = Get-CimInstance Win32_OperatingSystem
    $mem = Get-CimInstance Win32_PerfFormattedData_PerfOS_Memory

    # La standby est le cache que Windows rend instantanément : on l'additionne
    # pour montrer qu'une RAM « pleine » est en grande partie du cache.
    $standby = $mem.StandbyCacheCoreBytes + $mem.StandbyCacheNormalPriorityBytes + $mem.StandbyCacheReserveBytes

    # Le processus « Memory Compression » porte la mémoire compressée par Windows.
    $compression = Get-Process -Name 'Memory Compression' -ErrorAction SilentlyContinue
    $compressionMo = 0
    if ($compression) { $compressionMo = [math]::Round($compression.WorkingSet64 / $MO) }

    [pscustomobject]@{
        Horodatage       = (Get-Date).ToString('yyyy-MM-dd HH:mm:ss')
        TotalMo          = [math]::Round($os.TotalVisibleMemorySize / 1KB)
        DisponibleMo     = [math]::Round($mem.AvailableBytes / $MO)
        StandbyMo        = [math]::Round($standby / $MO)
        ModifieeMo       = [math]::Round($mem.ModifiedPageListBytes / $MO)
        CommitMo         = [math]::Round($mem.CommittedBytes / $MO)
        LimiteCommitMo   = [math]::Round($mem.CommitLimit / $MO)
        CompressionMo    = $compressionMo
        # Pages lues sur disque : inclut le chargement normal des programmes, donc
        # seul un niveau élevé ET durable avec peu de RAM disponible est inquiétant.
        PagesParSec      = $mem.PagesInputPersec
    }
}

function Get-GrosProcessus {
    <# Renvoie les processus les plus gourmands, regroupés par nom (Chrome et
       Teams lancent des dizaines de processus : c'est leur somme qui compte). #>
    param([string]$Horodatage)

    Get-Process | Group-Object ProcessName | ForEach-Object {
        [pscustomobject]@{
            Horodatage   = $Horodatage
            Nom          = $_.Name
            NbProcessus  = $_.Count
            # Mémoire privée : ce que le processus a réellement réservé pour lui.
            # Le working set affiché par le Gestionnaire des tâches varie trop au gré de Windows.
            PriveeMo     = [math]::Round(($_.Group | Measure-Object PrivateMemorySize64 -Sum).Sum / $MO)
            WorkingSetMo = [math]::Round(($_.Group | Measure-Object WorkingSet64 -Sum).Sum / $MO)
        }
    } | Sort-Object PriveeMo -Descending | Select-Object -First $NB_PROCESSUS_RELEVES
}

function Start-Mesure {
    <# Boucle de relevés jusqu'à la fin de la durée demandée (Ctrl+C l'arrête proprement :
       chaque relevé est déjà écrit sur disque). #>
    New-Item -ItemType Directory -Force -Path $Dossier | Out-Null
    $fin = (Get-Date).AddHours($DureeHeures)
    Write-Host "Relevé toutes les $IntervalleMinutes min jusqu'à $($fin.ToString('HH:mm')). Ctrl+C pour arrêter."
    Write-Host "Fichiers : $Dossier"

    while ((Get-Date) -lt $fin) {
        $etat = Get-EtatMemoire
        $etat | Export-Csv $cheminSysteme -Append -NoTypeInformation -Encoding UTF8 -Delimiter ';'
        Get-GrosProcessus -Horodatage $etat.Horodatage |
            Export-Csv $cheminProcessus -Append -NoTypeInformation -Encoding UTF8 -Delimiter ';'

        $pctCommit = [math]::Round(100 * $etat.CommitMo / $etat.LimiteCommitMo)
        Write-Host ("{0}  disponible {1} Mo  commit {2} %  compressée {3} Mo" -f `
            $etat.Horodatage.Substring(11), $etat.DisponibleMo, $pctCommit, $etat.CompressionMo)

        Start-Sleep -Seconds ($IntervalleMinutes * 60)
    }
    Write-Host 'Terminé. Lancer avec -Rapport pour le diagnostic.'
}

# --- Rapport ---------------------------------------------------------------

function Show-Rapport {
    <# Lit les CSV et affiche le diagnostic en clair. #>
    if (-not (Test-Path $cheminSysteme)) { throw "Aucun relevé dans $Dossier : lancer d'abord la mesure." }

    # @() : avec un seul relevé, Import-Csv renvoie un objet seul et non un tableau.
    $sys = @(Import-Csv $cheminSysteme -Delimiter ';' | ForEach-Object {
        foreach ($p in $_.PSObject.Properties) { if ($p.Name -ne 'Horodatage') { $p.Value = [double]$p.Value } }
        $_
    })
    $total = $sys[0].TotalMo
    $minDispo  = ($sys | Measure-Object DisponibleMo -Minimum).Minimum
    $maxCommit = ($sys | ForEach-Object { 100 * $_.CommitMo / $_.LimiteCommitMo } | Measure-Object -Maximum).Maximum
    $maxCompr  = ($sys | Measure-Object CompressionMo -Maximum).Maximum
    $moyPages  = ($sys | Measure-Object PagesParSec -Average).Average

    Write-Host ''
    Write-Host "=== Système ($($sys.Count) relevés, du $($sys[0].Horodatage) au $($sys[-1].Horodatage)) ==="
    Write-Host ("RAM installée          : {0:N0} Mo" -f $total)
    Write-Host ("Disponible au plus bas : {0:N0} Mo ({1:N0} %)" -f $minDispo, (100 * $minDispo / $total))
    Write-Host ("Commit au plus haut    : {0:N0} % de la limite" -f $maxCommit)
    Write-Host ("Mémoire compressée max : {0:N0} Mo" -f $maxCompr)
    Write-Host ("Pages lues sur disque  : {0:N0} /s en moyenne" -f $moyPages)

    # Seuils de lecture : en dessous de 10 % disponible ou au-dessus de 85 % de commit,
    # Windows commence à paginer pour de bon et le PC ralentit.
    Write-Host ''
    if ($minDispo -lt 0.10 * $total -or $maxCommit -gt 85) {
        Write-Host 'Verdict : la RAM a réellement manqué à certains moments.' -ForegroundColor Yellow
    } else {
        Write-Host 'Verdict : la RAM n''a jamais manqué. Le « plein » affiché est du cache.' -ForegroundColor Green
    }

    if (-not (Test-Path $cheminProcessus)) { return }
    # Conversion en nombres dès la lecture : en 5.1, Measure-Object n'accepte
    # pas de bloc de script et trierait le texte (« 900 » avant « 1200 »).
    $proc = @(Import-Csv $cheminProcessus -Delimiter ';' | ForEach-Object { $_.PriveeMo = [double]$_.PriveeMo; $_ })

    Write-Host ''
    Write-Host '=== Plus gros consommateurs (mémoire privée, moyenne) ==='
    $proc | Group-Object Nom | ForEach-Object {
        $stats = $_.Group | Measure-Object PriveeMo -Average -Maximum
        [pscustomobject]@{ Nom = $_.Name; MoyenMo = [math]::Round($stats.Average); MaxMo = $stats.Maximum }
    } | Sort-Object MoyenMo -Descending | Select-Object -First 10 | Format-Table -AutoSize

    Write-Host '=== Croissance continue (fuite probable) ==='
    $suspects = $proc | Group-Object Nom | Where-Object { $_.Count -ge 4 } | ForEach-Object {
        $valeurs = @($_.Group | ForEach-Object { $_.PriveeMo })
        $hausses = 0
        for ($i = 1; $i -lt $valeurs.Count; $i++) { if ($valeurs[$i] -gt $valeurs[$i - 1]) { $hausses++ } }
        $croissance = $valeurs[-1] - $valeurs[0]
        if ($croissance -ge $SEUIL_FUITE_MO -and $hausses -ge $PART_HAUSSE_FUITE * ($valeurs.Count - 1)) {
            [pscustomobject]@{ Nom = $_.Name; DebutMo = $valeurs[0]; FinMo = $valeurs[-1]; CroissanceMo = $croissance }
        }
    }
    if ($suspects) { $suspects | Sort-Object CroissanceMo -Descending | Format-Table -AutoSize }
    else { Write-Host 'Aucune.' }
}

# --- Point d'entrée --------------------------------------------------------

if ($Rapport) { Show-Rapport } else { Start-Mesure }
