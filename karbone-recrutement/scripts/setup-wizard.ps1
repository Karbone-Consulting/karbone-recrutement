# Assistant graphique d'installation Karbone Recrutement (WPF).
# Le rendu vit dans ui\theme.xaml + ui\wizard.xaml ; ce script ne fait que
# cabler les controles et enchainer les commandes Node / Python.
# Doit tourner en apartment STA (voir Installer.cmd).
# -Dev : débloque tous les onglets pour retravailler l'UI (auto si dépôt .git).
param([switch]$Dev)

$ErrorActionPreference = "Stop"
# Per-monitor DPI : sans cela, Windows peut agrandir la fenetre au-dela de la zone utile.
try {
    if (-not ([System.Management.Automation.PSTypeName]"KarboneNativeDpi").Type) {
        Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class KarboneNativeDpi {
    [DllImport("user32.dll", SetLastError = true)]
    static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    public static void EnablePerMonitorV2() {
        SetProcessDpiAwarenessContext(new IntPtr(-4));
    }
}
"@
    }
    [KarboneNativeDpi]::EnablePerMonitorV2() | Out-Null
} catch { }

Add-Type -AssemblyName PresentationFramework
Add-Type -AssemblyName PresentationCore
Add-Type -AssemblyName WindowsBase
Add-Type -AssemblyName System.Windows.Forms   # uniquement pour FolderBrowserDialog

. "$PSScriptRoot\setup-core.ps1"

# ---------------------------------------------------------------- chargement UI

function Import-XamlFile([string]$Path) {
    if (-not (Test-Path $Path)) { throw "Fichier XAML introuvable : $Path" }
    $doc = New-Object System.Xml.XmlDocument
    $doc.LoadXml((Get-Content -LiteralPath $Path -Raw -Encoding UTF8))
    # XamlReader est plus tolerant sans les commentaires XML.
    foreach ($c in @($doc.SelectNodes("//comment()"))) { $null = $c.ParentNode.RemoveChild($c) }
    $reader = New-Object System.Xml.XmlNodeReader $doc
    return [System.Windows.Markup.XamlReader]::Load($reader)
}

# L'Application doit exister AVANT le parse de wizard.xaml : les {StaticResource}
# de la fenetre sont resolus en remontant jusqu'a Application.Resources.
if ($null -eq [System.Windows.Application]::Current) {
    $app = New-Object System.Windows.Application
    $app.ShutdownMode = [System.Windows.ShutdownMode]::OnExplicitShutdown
}
[System.Windows.Application]::Current.Resources = Import-XamlFile (Join-Path $PSScriptRoot "ui\theme.xaml")
$script:Window = Import-XamlFile (Join-Path $PSScriptRoot "ui\wizard.xaml")

# Adapter a la zone utile (barre des taches, petits ecrans, DPI) — rappeler apres Loaded.
function Fit-WizardToScreen([System.Windows.Window]$Win) {
    $wa = [System.Windows.SystemParameters]::WorkArea
    $maxW = [Math]::Max(640, [int]($wa.Width - 20))
    $maxH = [Math]::Max(400, [int]($wa.Height - 20))

    $Win.MaxWidth = $maxW
    $Win.MaxHeight = $maxH
    $Win.MinWidth = [Math]::Min(640, $maxW)
    $Win.MinHeight = [Math]::Min(400, $maxH)

    $wantW = [Math]::Min(860, $maxW)
    $wantH = [Math]::Min(540, [int]($maxH * 0.9))
    if ($Win.Width -gt $maxW -or $Win.Width -lt 1) { $Win.Width = $wantW }
    if ($Win.Height -gt $maxH -or $Win.Height -lt 1) { $Win.Height = $wantH }
    if ($Win.Width -gt $maxW) { $Win.Width = $maxW }
    if ($Win.Height -gt $maxH) { $Win.Height = $maxH }

    $w = if ($Win.ActualWidth -gt 0) { $Win.ActualWidth } else { $Win.Width }
    $h = if ($Win.ActualHeight -gt 0) { $Win.ActualHeight } else { $Win.Height }

    $Win.WindowStartupLocation = [System.Windows.WindowStartupLocation]::Manual
    $Win.WindowState = [System.Windows.WindowState]::Normal
    $Win.Left = $wa.Left + (($wa.Width - $w) / 2)
    $Win.Top = $wa.Top + (($wa.Height - $h) / 2)
    if ($Win.Top -lt $wa.Top + 6) { $Win.Top = $wa.Top + 6 }
    if ($Win.Left -lt $wa.Left + 6) { $Win.Left = $wa.Left + 6 }
    if ($Win.Top + $h -gt $wa.Top + $wa.Height - 6) {
        $Win.Top = [Math]::Max($wa.Top + 6, $wa.Top + $wa.Height - $h - 6)
    }
}
Fit-WizardToScreen $script:Window
$script:Window.Add_SourceInitialized({ Fit-WizardToScreen $script:Window })
$script:Window.Add_Loaded({
    Fit-WizardToScreen $script:Window
    $script:Window.Activate()
})

$script:Ui = @{}
foreach ($name in @(
    "SidebarSubtitle", "StepList",
    "StepEyebrow", "StepTitle", "StepSubtitle", "BusyBar",
    "Banner", "BannerIcon", "BannerText", "PanelHost",
    "StepPrereq", "PrereqList", "BtnPrereqReload", "BtnDlNode", "BtnDlPython",
    "StepModules", "CardTri", "HintTri", "ModTri", "CardVivier", "HintVivier", "ModVivier",
    "CardBoond", "HintBoond", "ModBoond",
    "CardEchanges", "HintEchanges", "ModEchanges",
    "CardCr", "HintCr", "ModCr", "ModSchedulers",
    "StepDeps", "DepsPlan", "BtnInstallDeps",
    "StepOutlook", "BtnOutlookLogin", "BtnOutlookSkip",
    "StepFolders", "BtnFoldersLoad", "BtnFoldersApply", "FoldersTree", "FoldersPick",
    "StepRules", "RuleModeConfigure", "RuleModeImport", "RuleModeSeed", "ImportRow", "RulesManualPanel",
    "TxtImportPath", "BtnBrowseImport", "SchoolsHost", "LblRejectValue", "SliderReject",
    "LblContactValue", "SliderContact", "TxtExcluded", "TxtRequired", "BtnSaveRules",
    "StepBoond", "TxtBoondLogin", "TxtBoondPassword", "BtnBoondTest", "BtnBoondSkip",
    "StepEchanges",
    "StepCr", "CrProgressRow",
    "CrBadge1", "CrBadge1Text", "CrBadge2", "CrBadge2Text", "CrBadge3", "CrBadge3Text", "CrBadge4", "CrBadge4Text",
    "CrPanel1", "CrPanel2", "CrPanel3", "CrPanel4", "CrImg1", "CrImg2", "CrImg3", "CrRecapList", "CrSkipEarlyRow",
    "TxtGeminiKey", "TxtAzureClientId", "TxtAzureClientSecret", "TxtAzureTenantId", "TxtAzureRefreshToken",
    "BtnCrOpenGemini", "BtnCrValidate1", "BtnCrOpenAzure", "BtnCrBack2", "BtnCrValidate2",
    "BtnCrConnectMs", "BtnCrBack3", "BtnCrValidate3", "BtnCrTestOneNote", "BtnCrBack4", "BtnCrFinish",
    "BtnCrSkip", "BtnCrSkipEarly", "BtnCrDoc",
    "StepDone", "DoneTitle", "DoneSubtitle", "DoneSummary", "BtnOpenFolder", "BtnOpenDoc",
    "LogPanel", "LogBox", "BtnBack", "BtnClose", "BtnNext"
)) {
    $ctl = $script:Window.FindName($name)
    if ($null -eq $ctl) { throw "Controle « $name » absent de wizard.xaml" }
    $script:Ui[$name] = $ctl
}

function Get-Res([string]$Key) { return [System.Windows.Application]::Current.Resources[$Key] }
function Th($l, $t, $r, $b) { return New-Object System.Windows.Thickness($l, $t, $r, $b) }

function Write-JsonFile([string]$Path, $Value, [int]$Depth = 6) {
    # UTF-8 sans BOM : json.load de Python et JSON.parse de Node rejettent le BOM
    # que Set-Content -Encoding UTF8 ajoute en PowerShell 5.1.
    New-Item -ItemType Directory -Force -Path (Split-Path $Path) | Out-Null
    $json = $Value | ConvertTo-Json -Depth $Depth
    [System.IO.File]::WriteAllText($Path, $json, (New-Object System.Text.UTF8Encoding $false))
}

function Update-Ui {
    # Equivalent WPF de DoEvents : vide la file du dispatcher jusqu'au rendu.
    try {
        $null = $script:Window.Dispatcher.Invoke(
            [System.Windows.Threading.DispatcherPriority]::Background, [action] {})
    } catch { }
}

# ---------------------------------------------------------------------- etat

$InstallRoot = Split-Path -Parent $PSScriptRoot
# Mode aperçu UI : tous les onglets cliquables (lance en dev / dépôt source / -Dev).
$script:DevPreview = [bool]$Dev -or ($env:KARBONE_WIZARD_DEV -eq "1") -or (
    (Test-Path -LiteralPath (Join-Path $InstallRoot ".git")) -or
    (Test-Path -LiteralPath (Join-Path $InstallRoot "FREEZE.md")))
$Roots = Get-PackageRoots -InstallRoot $InstallRoot

$State = @{
    StepIndex         = 0
    MaxReached        = 0
    Prereq            = $null
    FoldersJson       = $null
    SelectedSource    = $null
    VivierMode        = "configure"
    BoondLogin        = ""
    BoondConnected    = $false
    InstallSchedulers = $true
    SchedulersDone    = @()
    Completed         = @{}
    Modules           = @{ tri = $true; vivier = $true; boond = $true; echanges = $true; cr = $true }
    CrSubStep         = 1
    CrOkGemini        = $false
    CrOkAzure         = $false
    CrOkGraph         = $false
    CrOkDone          = $false
    CrSkipped         = $false
}

$global:KarboneWizard = @{
    Window      = $script:Window
    Ui          = $script:Ui
    State       = $State
    Roots       = $Roots
    InstallRoot = $InstallRoot
}

# ------------------------------------------------------------- journal / bandeau

function Add-Log([string]$msg) {
    $line = "{0:HH:mm:ss}  {1}" -f (Get-Date), $msg
    $box = $script:Ui.LogBox
    $box.AppendText($line + [Environment]::NewLine)
    $box.ScrollToEnd()
}

function Hide-Banner { $script:Ui.Banner.Visibility = "Collapsed" }

function Set-Banner {
    param(
        [ValidateSet("info", "ok", "warn", "error")][string]$Kind = "info",
        [Parameter(Mandatory = $true)][string]$Text
    )
    $map = @{
        info  = @{ Bg = "BrushAccentSoft";  Fg = "BrushAccent";  Glyph = 0xE946 }
        ok    = @{ Bg = "BrushSuccessSoft"; Fg = "BrushSuccess"; Glyph = 0xE73E }
        warn  = @{ Bg = "BrushWarnSoft";    Fg = "BrushWarn";    Glyph = 0xE7BA }
        error = @{ Bg = "BrushDangerSoft";  Fg = "BrushDanger";  Glyph = 0xE783 }
    }
    $s = $map[$Kind]
    $script:Ui.Banner.Background = Get-Res $s.Bg
    $script:Ui.Banner.BorderBrush = Get-Res $s.Fg
    $script:Ui.BannerIcon.Foreground = Get-Res $s.Fg
    $script:Ui.BannerIcon.Text = [string][char]$s.Glyph
    $textBrush = if ($Kind -eq "info") { "BrushInk" } else { $s.Fg }
    $script:Ui.BannerText.Foreground = Get-Res $textBrush
    # Une erreur Node/Python tient parfois sur 40 lignes : on garde l'essentiel.
    $clean = ($Text -replace "`r", "").Trim()
    if ($clean.Length -gt 600) { $clean = $clean.Substring(0, 600) + " […]" }
    $script:Ui.BannerText.Text = $clean
    $script:Ui.Banner.Visibility = "Visible"
}

function Set-Hint($Target, [string]$Text) {
    if ($null -eq $Target) { return }
    if ([string]::IsNullOrWhiteSpace($Text)) {
        $Target.Text = ""
        $Target.Visibility = "Collapsed"
    } else {
        $Target.Text = $Text
        $Target.Visibility = "Visible"
    }
}

function Set-NextEnabled([bool]$Enabled) { $script:Ui.BtnNext.IsEnabled = $Enabled }

function Start-Busy([string]$Message) {
    $script:Ui.BusyBar.Visibility = "Visible"
    $script:Ui.BtnNext.IsEnabled = $false
    $script:Ui.BtnBack.IsEnabled = $false
    $script:Window.Cursor = [System.Windows.Input.Cursors]::Wait
    if ($Message) { Set-Banner -Kind info -Text $Message }
    Update-Ui
}

function Stop-Busy {
    $script:Ui.BusyBar.Visibility = "Collapsed"
    $script:Window.Cursor = $null
    $script:Ui.BtnBack.IsEnabled = ($State.StepIndex -gt 0)
    Update-Ui
}

function Open-InstallDoc([string]$RelativePath) {
    $doc = Join-Path $global:KarboneWizard.InstallRoot $RelativePath
    if (-not (Test-Path $doc)) {
        Set-Banner -Kind warn -Text ("Fichier introuvable : " + $doc)
        return
    }
    try {
        # Pas d'association .md fiable sur Windows : ouvrir avec le Bloc-notes.
        Start-Process -FilePath "notepad.exe" -ArgumentList "`"$doc`""
    } catch {
        Set-Banner -Kind warn -Text $_.Exception.Message
    }
}

# ------------------------------------------------------------------- composants

function New-StatusCard {
    param(
        [bool]$Ok,
        [string]$Title,
        [string]$Detail,
        [string]$OkLabel = "OK",
        [string]$KoLabel = "MANQUANT",
        [bool]$Blocking = $true
    )
    $tone = if ($Ok) { "BrushSuccess" } elseif ($Blocking) { "BrushDanger" } else { "BrushWarn" }
    $toneSoft = if ($Ok) { "BrushSuccessSoft" } elseif ($Blocking) { "BrushDangerSoft" } else { "BrushWarnSoft" }

    $card = New-Object System.Windows.Controls.Border
    $card.Style = Get-Res "CardStyle"
    $card.Padding = Th 16 13 16 13
    $card.Margin = Th 0 0 0 10

    $grid = New-Object System.Windows.Controls.Grid
    foreach ($colWidth in @("Auto", "Auto", "Star", "Auto")) {
        $cd = New-Object System.Windows.Controls.ColumnDefinition
        if ($colWidth -eq "Auto") { $cd.Width = [System.Windows.GridLength]::Auto }
        $grid.ColumnDefinitions.Add($cd)
    }

    $dot = New-Object System.Windows.Controls.Border
    $dot.Width = 9; $dot.Height = 9; $dot.CornerRadius = New-Object System.Windows.CornerRadius(5)
    $dot.Background = Get-Res $tone
    $dot.VerticalAlignment = "Center"
    [System.Windows.Controls.Grid]::SetColumn($dot, 0)
    $grid.Children.Add($dot) | Out-Null

    $t = New-Object System.Windows.Controls.TextBlock
    $t.Text = $Title
    $t.Style = Get-Res "TextBase"
    $t.FontWeight = "SemiBold"
    $t.Margin = Th 12 0 0 0
    $t.VerticalAlignment = "Center"
    [System.Windows.Controls.Grid]::SetColumn($t, 1)
    $grid.Children.Add($t) | Out-Null

    $d = New-Object System.Windows.Controls.TextBlock
    $d.Text = if ([string]::IsNullOrWhiteSpace($Detail)) { "—" } else { $Detail.Trim() }
    $d.Style = Get-Res "TextSmall"
    $d.TextWrapping = "NoWrap"
    $d.TextTrimming = "CharacterEllipsis"
    $d.TextAlignment = "Right"
    $d.Margin = Th 18 0 14 0
    $d.VerticalAlignment = "Center"
    [System.Windows.Controls.Grid]::SetColumn($d, 2)
    $grid.Children.Add($d) | Out-Null

    $pill = New-Object System.Windows.Controls.Border
    $pill.Style = Get-Res "StatusPill"
    $pill.Background = Get-Res $toneSoft
    $pt = New-Object System.Windows.Controls.TextBlock
    $pt.Style = Get-Res "StatusPillText"
    $pt.Foreground = Get-Res $tone
    $pt.Text = if ($Ok) { $OkLabel } else { $KoLabel }
    $pill.Child = $pt
    [System.Windows.Controls.Grid]::SetColumn($pill, 3)
    $grid.Children.Add($pill) | Out-Null

    $card.Child = $grid
    return $card
}

function New-BulletLine([string]$Text, [string]$Glyph = "") {
    $sp = New-Object System.Windows.Controls.StackPanel
    $sp.Orientation = "Horizontal"
    $sp.Margin = Th 0 0 0 7

    $icon = New-Object System.Windows.Controls.TextBlock
    $icon.FontFamily = Get-Res "FontIcon"
    $icon.FontSize = 11
    $icon.Foreground = Get-Res "BrushAccent"
    $icon.VerticalAlignment = "Top"
    $icon.Margin = Th 0 3 0 0
    $icon.Text = if ($Glyph) { $Glyph } else { [string][char]0xE73E }
    $sp.Children.Add($icon) | Out-Null

    $tb = New-Object System.Windows.Controls.TextBlock
    $tb.Style = Get-Res "TextSmall"
    $tb.Text = $Text
    $tb.Margin = Th 10 0 0 0
    $tb.MaxWidth = 560
    $sp.Children.Add($tb) | Out-Null
    return $sp
}

function New-SummaryRow([string]$Label, [string]$Value) {
    $grid = New-Object System.Windows.Controls.Grid
    $grid.Margin = Th 0 0 0 8
    $c1 = New-Object System.Windows.Controls.ColumnDefinition
    $c1.Width = New-Object System.Windows.GridLength(170)
    $c2 = New-Object System.Windows.Controls.ColumnDefinition
    $grid.ColumnDefinitions.Add($c1); $grid.ColumnDefinitions.Add($c2)

    $l = New-Object System.Windows.Controls.TextBlock
    $l.Style = Get-Res "TextSmall"
    $l.Text = $Label
    [System.Windows.Controls.Grid]::SetColumn($l, 0)
    $grid.Children.Add($l) | Out-Null

    $v = New-Object System.Windows.Controls.TextBlock
    $v.Style = Get-Res "TextBase"
    $v.Text = $Value
    [System.Windows.Controls.Grid]::SetColumn($v, 1)
    $grid.Children.Add($v) | Out-Null
    return $grid
}

# ---------------------------------------------------------------- flux d'etapes

$script:StepCatalog = @{
    modules = @{
        Panel = "StepModules"; Nav = "Modules"; Enter = "Enter-StepModules"
        Title = "Que voulez-vous installer ?"
        Sub   = "Activez les briques Outlook et/ou BoondManager : la suite de l'installation s'adapte à votre sélection."
        Help  = "Les modules Outlook (tri, vivier) lisent votre boîte. Les modules BoondManager (upload, échanges mail, compte-rendu) créent les fiches. Le vivier a besoin du tri ; les échanges et le compte-rendu ont besoin de l'upload Boond."
    }
    env = @{
        Panel = "StepPrereq"; Nav = "Environnement"; Enter = "Enter-StepEnv"
        Title = "Environnement"
        Sub   = "Vérification de Node/Python (fournis dans le package) puis préparation des paquets du projet."
        Help  = "Node.js et Python sont embarqués sous vendor/ si absents du poste. Un clic prépare ensuite les .venv et le connecteur Outlook selon les modules choisis."
    }
    outlook = @{
        Panel = "StepOutlook"; Nav = "Connexion Outlook"; Enter = "Enter-StepOutlook"
        Title = "Connexion Outlook"
        Sub   = "Autorisez l'accès à votre boîte pour lire les candidatures et l'agenda."
        Help  = "La session Outlook permet de lire les mails de candidature et les entretiens Teams de votre agenda. Un navigateur s'ouvre pour vous authentifier ; le jeton reste sur ce poste et expire environ toutes les 24 h."
    }
    folders = @{
        Panel = "StepFolders"; Nav = "Dossiers Outlook"; Enter = "Enter-StepFolders"
        Title = "Dossiers Outlook"
        Sub   = "Choisissez le dossier qui reçoit les candidatures, puis créez les dossiers de tri."
        Help  = "Le dossier source est scanné à chaque passe. Les sous-dossiers À contacter / À définir / Exclus reçoivent le résultat du tri. La même configuration est écrite pour les modules Tri et Boond."
    }
    rules = @{
        Panel = "StepRules"; Nav = "Vivier & règles"; Enter = "Enter-StepRules"
        Title = "Vivier & règles"
        Sub   = "Définissez vos critères avant le premier recrutement."
        Help  = "Les règles manual restent sous votre contrôle ; les règles auto s'affinent le soir à partir de vos réponses mail."
    }
    boond = @{
        Panel = "StepBoond"; Nav = "Upload Boond"; Enter = "Enter-StepBoond"
        Title = "Connexion Boond"
        Sub   = "Identifiants API pour créer les fiches candidat."
        Help  = "Sur votre fiche utilisateur Boond, activez BasicAuth API Rest. Les identifiants restent locaux."
    }
    echanges = @{
        Panel = "StepEchanges"; Nav = "Échange mail"; Enter = "Enter-StepEchanges"
        Title = "Échanges mail"
        Sub   = "Les conversations Outlook de tous les collègues se retrouvent dans une seule Note Boond."
        Help  = "Chaque poste pousse les mails de sa boîte. L'action « Échanges mail » de la fiche est relue, fusionnée par date, puis mise à jour. Aucun réglage supplémentaire ici."
    }
    cr = @{
        Panel = "StepCr"; Nav = "CR auto"; Enter = "Enter-StepCr"
        Title = "Compte-rendu automatisé"
        Sub   = "Parcours guidé : Gemini, application Azure, connexion OneNote, puis contrôle."
        Help  = "Quatre sous-étapes dans cet écran. Chaque validation débloque la suivante."
    }
    done = @{
        Panel = "StepDone"; Nav = "Terminé"; Enter = "Enter-StepDone"
        Title = "Terminé"
        Sub   = "Récapitulatif de ce qui a été installé sur ce poste."
        Help  = "Pour tester sans toucher à votre production, dézippez le package dans un autre dossier (bac à sable) avant d'installer les tâches planifiées."
    }
}

function Get-WizardFlow {
    # Aperçu UI : toujours le parcours complet pour inspecter chaque page.
    if ($script:DevPreview) {
        return @(
            "modules", "env", "outlook", "folders", "rules",
            "boond", "echanges", "cr", "done"
        )
    }
    $m = $global:KarboneWizard.State.Modules
    # Commun → tout Outlook → tout Boond → termine.
    $flow = @("modules", "env")
    if ($m.tri -or $m.vivier -or $m.boond -or $m.echanges) {
        $flow += "outlook"
        if ($m.tri -or $m.boond) { $flow += "folders" }
        if ($m.tri)              { $flow += "rules" }
    }
    if ($m.boond) {
        $flow += "boond"
        $flow += "echanges"
        $flow += "cr"
    }
    return $flow + @("done")
}

function Add-SidebarSection([System.Windows.Controls.Panel]$List, [string]$Title) {
    $lbl = New-Object System.Windows.Controls.TextBlock
    $lbl.Style = Get-Res "SidebarSectionLabel"
    $lbl.Text = $Title.ToUpperInvariant()
    $lbl.IsHitTestVisible = $false
    $List.Children.Add($lbl) | Out-Null
}

function Update-Sidebar {
    param([string[]]$Flow, [int]$Current)
    $list = $script:Ui.StepList
    $list.Children.Clear()
    $maxReached = if ($script:DevPreview) { $Flow.Count - 1 } else { [int]$State.MaxReached }
    $outlookIds = @("outlook", "folders", "rules")
    $boondIds = @("boond", "echanges", "cr")
    $outlookHeaderDone = $false
    $boondHeaderDone = $false

    for ($i = 0; $i -lt $Flow.Count; $i++) {
        $stepId = $Flow[$i]
        if (-not $outlookHeaderDone -and ($outlookIds -contains $stepId)) {
            Add-SidebarSection $list "Outlook"
            $outlookHeaderDone = $true
        }
        if (-not $boondHeaderDone -and ($boondIds -contains $stepId)) {
            Add-SidebarSection $list "BoondManager"
            $boondHeaderDone = $true
        }

        $meta = $script:StepCatalog[$stepId]
        $done = ($i -lt $Current)
        $active = ($i -eq $Current)
        $reachable = ($i -le $maxReached)

        $row = New-Object System.Windows.Controls.Border
        $row.Style = Get-Res "StepItem"
        $row.Tag = $i
        if ($active) {
            $row.Background = New-Object System.Windows.Media.SolidColorBrush(
                [System.Windows.Media.Color]::FromArgb(30, 255, 255, 255))
        }

        $grid = New-Object System.Windows.Controls.Grid
        $c1 = New-Object System.Windows.Controls.ColumnDefinition
        $c1.Width = [System.Windows.GridLength]::Auto
        $c2 = New-Object System.Windows.Controls.ColumnDefinition
        $grid.ColumnDefinitions.Add($c1); $grid.ColumnDefinitions.Add($c2)

        $badge = New-Object System.Windows.Controls.Border
        $badge.Style = Get-Res "StepBadge"
        $bt = New-Object System.Windows.Controls.TextBlock
        $bt.Style = Get-Res "StepBadgeText"
        if ($done) {
            $badge.Background = Get-Res "BrushAccent"
            $badge.BorderBrush = Get-Res "BrushAccent"
            $bt.FontFamily = Get-Res "FontIcon"
            $bt.FontSize = 10
            $bt.Text = [string][char]0xE73E
            $bt.Foreground = [System.Windows.Media.Brushes]::White
        } elseif ($active) {
            $badge.Background = Get-Res "BrushAccent"
            $badge.BorderBrush = Get-Res "BrushAccent"
            $bt.Text = [string]($i + 1)
            $bt.Foreground = [System.Windows.Media.Brushes]::White
        } else {
            $badge.Background = [System.Windows.Media.Brushes]::Transparent
            $badge.BorderBrush = Get-Res "BrushSidebarLine"
            $bt.Text = [string]($i + 1)
            $bt.Foreground = Get-Res "BrushSidebarMuted"
        }
        $badge.Child = $bt
        [System.Windows.Controls.Grid]::SetColumn($badge, 0)
        $grid.Children.Add($badge) | Out-Null

        $lbl = New-Object System.Windows.Controls.TextBlock
        $lbl.Style = Get-Res "StepLabel"
        $lbl.Text = $meta.Nav
        if ($active) {
            $lbl.Foreground = [System.Windows.Media.Brushes]::White
            $lbl.FontWeight = "SemiBold"
        } elseif ($done -or $reachable) {
            $lbl.Foreground = Get-Res "BrushSidebarInk"
        } else {
            $lbl.Foreground = Get-Res "BrushSidebarMuted"
        }
        [System.Windows.Controls.Grid]::SetColumn($lbl, 1)
        $grid.Children.Add($lbl) | Out-Null

        $row.Child = $grid

        # Etapes deja atteintes : clic = retour (ou reconsultation).
        if ($reachable -and -not $active) {
            $row.Cursor = [System.Windows.Input.Cursors]::Hand
            $row.Add_MouseEnter({
                param($sender, $e)
                if ($sender.Background -is [System.Windows.Media.SolidColorBrush] -and
                    $sender.Background.Color.A -gt 0) { return }
                $sender.Background = New-Object System.Windows.Media.SolidColorBrush(
                    [System.Windows.Media.Color]::FromArgb(18, 255, 255, 255))
            })
            $row.Add_MouseLeave({
                param($sender, $e)
                $sender.Background = [System.Windows.Media.Brushes]::Transparent
            })
            $row.Add_MouseLeftButtonUp({
                param($sender, $e)
                Navigate-ToStep ([int]$sender.Tag)
            })
        }

        $list.Children.Add($row) | Out-Null
    }
}

function Navigate-ToStep([int]$TargetIndex) {
    $flow = Get-WizardFlow
    if ($TargetIndex -lt 0 -or $TargetIndex -ge $flow.Count) { return }
    if (-not $script:DevPreview -and $TargetIndex -gt [int]$State.MaxReached) { return }
    if ($TargetIndex -eq $State.StepIndex) { return }

    # Quitter Modules via la sidebar : persister la selection (le flux peut retrecir).
    if (-not $script:DevPreview -and $flow[$State.StepIndex] -eq "modules") {
        Save-ModuleSelection
        $flow = Get-WizardFlow
        if ($State.MaxReached -ge $flow.Count) { $State.MaxReached = $flow.Count - 1 }
        if ($TargetIndex -ge $flow.Count) { $TargetIndex = $flow.Count - 1 }
    }

    $State.StepIndex = $TargetIndex
    Show-CurrentStep
}

function Show-CurrentStep {
    $flow = Get-WizardFlow
    if ($State.StepIndex -ge $flow.Count) { $State.StepIndex = $flow.Count - 1 }
    if ($State.StepIndex -lt 0) { $State.StepIndex = 0 }
    if ($State.StepIndex -gt [int]$State.MaxReached) { $State.MaxReached = $State.StepIndex }
    if ($State.MaxReached -ge $flow.Count) { $State.MaxReached = $flow.Count - 1 }

    $id = $flow[$State.StepIndex]
    $meta = $script:StepCatalog[$id]

    foreach ($key in $script:StepCatalog.Keys) {
        $script:Ui[$script:StepCatalog[$key].Panel].Visibility = "Collapsed"
    }
    $script:Ui[$meta.Panel].Visibility = "Visible"

    $script:Ui.StepEyebrow.Text = "ÉTAPE {0} / {1}" -f ($State.StepIndex + 1), $flow.Count
    $script:Ui.StepTitle.Text = $meta.Title
    $script:Ui.StepSubtitle.Text = $meta.Sub
    Hide-Banner

    Update-Sidebar -Flow $flow -Current $State.StepIndex
    $script:Ui.BtnBack.IsEnabled = ($State.StepIndex -gt 0)
    $isLast = ($State.StepIndex -eq ($flow.Count - 1))
    $script:Ui.BtnNext.Content = if ($isLast) { "Terminer" } else { "Continuer" }

    & $meta.Enter
}

# -------------------------------------------------------------- environnement

function Refresh-PrereqCards {
    $State.Prereq = Test-Prerequisites -InstallRoot $InstallRoot
    Use-RuntimePath $State.Prereq
    $p = $State.Prereq
    $list = $script:Ui.PrereqList
    $list.Children.Clear()

    $pyVersion = if ($p.PythonVersion) { ($p.PythonVersion -replace "`r|`n", "").Trim() } else { "" }
    $nodeDetail = if ($p.NodeOk) {
        $src = if ($p.NodeSource -eq "vendor") { " (package)" } else { "" }
        "$($p.NodeVersion)$src"
    } else { [string]$p.NodeVersion }
    $pyDetail = if ($p.PythonOk) {
        $src = if ($p.PythonSource -eq "vendor") { " (package)" } else { "" }
        "$pyVersion$src"
    } else { $pyVersion }
    $npmDetail = if ($p.NpmOk) { [string]$p.NpmCmd } else { "" }

    $rows = @(
        @{ Ok = $p.NodeOk;    Label = "Node.js 18+";    Detail = $nodeDetail;     Blocking = $true }
        @{ Ok = $p.PythonOk;  Label = "Python 3.10+";   Detail = $pyDetail;       Blocking = $true }
        @{ Ok = $p.NpmOk;     Label = "npm";            Detail = $npmDetail;      Blocking = $true }
        @{ Ok = $Roots.TriOk; Label = "Projet Tri";     Detail = $Roots.TriRoot;  Blocking = $true }
        @{ Ok = $Roots.BoondOk; Label = "Projet Boond"; Detail = $Roots.BoondRoot; Blocking = $false }
    )

    $blockers = 0
    foreach ($row in $rows) {
        if (-not $row.Ok -and $row.Blocking) { $blockers++ }
        $koLabel = if ($row.Blocking) { "MANQUANT" } else { "ABSENT" }
        $list.Children.Add((New-StatusCard -Ok ([bool]$row.Ok) -Title $row.Label `
            -Detail ([string]$row.Detail) -KoLabel $koLabel -Blocking ([bool]$row.Blocking))) | Out-Null
    }

    $showDl = -not $p.VendorPresent
    $script:Ui.BtnDlNode.Visibility = if ($showDl) {
        [System.Windows.Visibility]::Visible
    } else {
        [System.Windows.Visibility]::Collapsed
    }
    $script:Ui.BtnDlPython.Visibility = $script:Ui.BtnDlNode.Visibility
    return $blockers
}

function Refresh-DepsPlan {
    $m = $State.Modules
    $plan = $script:Ui.DepsPlan
    $plan.Children.Clear()
    if ($m.tri -or $m.vivier) {
        $plan.Children.Add((New-BulletLine "Environnement Python du projet Tri")) | Out-Null
    }
    if ($m.boond -or $m.cr -or $m.echanges) {
        $plan.Children.Add((New-BulletLine "Environnement Python du projet Boond")) | Out-Null
    }
    $plan.Children.Add((New-BulletLine "Connecteur Outlook msoutlook-mcp")) | Out-Null
}

function Enter-StepEnv {
    $blockers = Refresh-PrereqCards
    Refresh-DepsPlan
    $script:Ui.BtnInstallDeps.IsEnabled = ($blockers -eq 0)

    if ($blockers -gt 0) {
        if ($State.Prereq.VendorPresent) {
            Set-Banner -Kind error -Text "Il manque $blockers composant(s). Vérifiez l'antivirus sur vendor/, puis relancez la détection."
        } else {
            Set-Banner -Kind error -Text "Il manque $blockers composant(s). Installez Node/Python via les liens, puis relancez la détection."
        }
        Set-NextEnabled $false
        return
    }

    if ($State.Completed["deps"]) {
        Set-Banner -Kind ok -Text "Environnement prêt — vous pouvez continuer."
        Set-NextEnabled $true
    } else {
        Set-Banner -Kind info -Text "Node/Python OK. Cliquez sur « Préparer l'environnement » pour installer les paquets du projet."
        Set-NextEnabled $false
    }
}

# ---------------------------------------------------------------- modules

function Sync-ModuleCards {
    if ($script:SyncingModules) { return }
    $script:SyncingModules = $true
    try {
        $u = $script:Ui
        $boondAvailable = [bool]$Roots.BoondOk

        if (-not $boondAvailable -and $u.ModBoond.IsChecked) { $u.ModBoond.IsChecked = $false }
        $u.ModBoond.IsEnabled = $boondAvailable
        $hintBoond = if ($boondAvailable) { "" } else { "Projet Boond absent du package : module indisponible." }
        Set-Hint $u.HintBoond $hintBoond

        $tri = [bool]$u.ModTri.IsChecked
        $boond = [bool]$u.ModBoond.IsChecked

        if (-not $tri -and $u.ModVivier.IsChecked) { $u.ModVivier.IsChecked = $false }
        $u.ModVivier.IsEnabled = $tri
        $hintVivier = if ($tri) { "" } else { "Activez « Tri des CV » : le vivier apprend à partir des candidats triés." }
        Set-Hint $u.HintVivier $hintVivier

        if (-not $boond -and $u.ModEchanges.IsChecked) { $u.ModEchanges.IsChecked = $false }
        $u.ModEchanges.IsEnabled = $boond
        $hintEch = if ($boond) { "" } else { "Activez « Upload dans BoondManager » : les échanges mail s'écrivent dans la fiche." }
        Set-Hint $u.HintEchanges $hintEch

        if (-not $boond -and $u.ModCr.IsChecked) { $u.ModCr.IsChecked = $false }
        $u.ModCr.IsEnabled = $boond
        $hintCr = if ($boond) { "" } else { "Activez « Upload dans BoondManager » : le compte-rendu s'écrit dans la fiche Boond." }
        Set-Hint $u.HintCr $hintCr

        $u.CardVivier.Opacity = if ($u.ModVivier.IsEnabled) { 1.0 } else { 0.55 }
        $u.CardBoond.Opacity = if ($u.ModBoond.IsEnabled) { 1.0 } else { 0.55 }
        $u.CardEchanges.Opacity = if ($u.ModEchanges.IsEnabled) { 1.0 } else { 0.55 }
        $u.CardCr.Opacity = if ($u.ModCr.IsEnabled) { 1.0 } else { 0.55 }

        $any = $tri -or $boond -or [bool]$u.ModVivier.IsChecked -or [bool]$u.ModEchanges.IsChecked -or [bool]$u.ModCr.IsChecked
        if ($any) { Hide-Banner } else { Set-Banner -Kind warn -Text "Sélectionnez au moins un module à installer." }
        Set-NextEnabled $any
    } finally {
        $script:SyncingModules = $false
    }
}

function Enter-StepModules {
    $m = $State.Modules
    $u = $script:Ui
    $script:SyncingModules = $true
    $u.ModTri.IsChecked = [bool]$m.tri
    $u.ModVivier.IsChecked = [bool]$m.vivier
    $u.ModBoond.IsChecked = [bool]$m.boond
    $u.ModEchanges.IsChecked = if ($null -eq $m.echanges) { [bool]$m.boond } else { [bool]$m.echanges }
    $u.ModCr.IsChecked = [bool]$m.cr
    $u.ModSchedulers.IsChecked = [bool]$State.InstallSchedulers
    $script:SyncingModules = $false
    Sync-ModuleCards
}

function Save-ModuleSelection {
    $u = $script:Ui
    $m = $State.Modules
    $m.tri = [bool]$u.ModTri.IsChecked
    $m.vivier = [bool]$u.ModVivier.IsChecked
    $m.boond = [bool]$u.ModBoond.IsChecked
    $m.echanges = [bool]$u.ModEchanges.IsChecked
    $m.cr = [bool]$u.ModCr.IsChecked
    $State.InstallSchedulers = [bool]$u.ModSchedulers.IsChecked

    $path = Join-Path $InstallRoot "data\modules.json"
    try {
        Write-JsonFile $path ([ordered]@{
            tri = $m.tri; vivier = $m.vivier; boond = $m.boond
            echanges = $m.echanges; cr = $m.cr
            schedulers = $State.InstallSchedulers
        })
        $on = @(($m.GetEnumerator() | Where-Object { $_.Value } | ForEach-Object { $_.Key }))
        Add-Log ("Modules retenus : " + (($on | Sort-Object) -join ", "))
    } catch {
        Add-Log ("Warn modules.json : " + $_.Exception.Message)
    }
}

# ------------------------------------------------------------ (env.deps inline)

$script:Ui.BtnInstallDeps.Add_Click({
    $m = $State.Modules
    try {
        $script:Ui.BtnInstallDeps.IsEnabled = $false
        Start-Busy "Installation en cours — cette fenêtre peut sembler figée pendant 1 à 3 minutes."
        Add-Log "Preparation (deblocage scripts)..."
        Update-Ui
        $State.Prereq = Test-Prerequisites -InstallRoot $InstallRoot
        Use-RuntimePath $State.Prereq
        if (-not $State.Prereq.AllOk) {
            throw "Node/Python/npm introuvables. Relancez la détection ci-dessus."
        }
        Add-Log ("Runtimes : Node=$($State.Prereq.NodeSource) Python=$($State.Prereq.PythonSource)")
        Unblock-InstallTree $InstallRoot
        Update-Ui
        if ($m.tri -or $m.vivier) {
            Add-Log "Installation venv Tri..."
            Update-Ui
            [void](Install-ProjectVenv -ProjectRoot $Roots.TriRoot -PythonExe $State.Prereq.PythonExe)
        }
        if ($m.boond -or $m.echanges -or $m.cr) {
            Add-Log "Installation venv Boond..."
            Update-Ui
            [void](Install-ProjectVenv -ProjectRoot $Roots.BoondRoot -PythonExe $State.Prereq.PythonExe)
        }
        Add-Log "Connecteur Outlook msoutlook-mcp..."
        Update-Ui
        [void](Install-MsOutlookMcp -NodeExe $State.Prereq.NodeExe -NpmCmd $State.Prereq.NpmCmd -ProbeRoot $Roots.TriRoot)
        Add-Log "Environnement OK."
        $State.Completed["deps"] = $true
        Stop-Busy
        Set-Banner -Kind ok -Text "Environnement prêt — vous pouvez continuer."
        Set-NextEnabled $true
    } catch {
        Add-Log ("ERREUR environnement : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
        Set-NextEnabled ([bool]$State.Completed["deps"])
    } finally {
        $script:Ui.BtnInstallDeps.IsEnabled = $true
    }
})

# ------------------------------------------------------------ outlook

# -------------------------------------------------------------- 4. outlook

function Enter-StepOutlook {
    # Non bloquant : une session peut deja etre active depuis un precedent usage.
    Set-NextEnabled $true
}

$script:Ui.BtnOutlookLogin.Add_Click({
    try {
        $script:Ui.BtnOutlookLogin.IsEnabled = $false
        Start-Busy "Un navigateur va s'ouvrir — authentifiez-vous puis revenez ici."
        Push-Location $Roots.TriRoot
        # --force : efface la session AppData et rouvre le navigateur (utile pour retester l'install)
        & $State.Prereq.NodeExe (Join-Path $Roots.TriRoot "scripts\outlook-login.mjs") --force
        $code = $LASTEXITCODE
        Pop-Location
        if ($code -ne 0) { throw "Connexion Outlook echouee (code $code)" }
        Add-Log "Outlook connecte (reco forcee)."
        $State.Completed["outlook"] = $true
        Stop-Busy
        Set-Banner -Kind ok -Text "Session Outlook active."
    } catch {
        Add-Log ("ERREUR Outlook : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
    } finally {
        $script:Ui.BtnOutlookLogin.IsEnabled = $true
        Set-NextEnabled $true
    }
})

$script:Ui.BtnOutlookSkip.Add_Click({
    Add-Log "Connexion Outlook conservee (session existante)."
    Set-Banner -Kind info -Text "On garde la session Outlook déjà enregistrée sur ce poste."
    Set-NextEnabled $true
})

# ------------------------------------------------------- 5. dossiers Outlook

function Enter-StepFolders {
    $done = [bool]$State.Completed["folders"]
    $script:Ui.BtnFoldersApply.IsEnabled = ($null -ne $State.FoldersJson)
    if ($State.SelectedSource) {
        $script:Ui.FoldersPick.Text = "Dossier source : " + $State.SelectedSource.path
    }
    Set-NextEnabled $done
}

function Add-FolderNodes($Folders) {
    $tree = $script:Ui.FoldersTree
    $tree.Items.Clear()
    $byDepth = @{}
    foreach ($f in $Folders) {
        $item = New-Object System.Windows.Controls.TreeViewItem
        $item.Header = "{0}   ({1})" -f $f.name, $f.count
        $item.Tag = $f
        $item.IsExpanded = ([int]$f.depth -lt 1)
        $depth = [int]$f.depth
        if ($depth -eq 0 -or -not $byDepth.ContainsKey($depth - 1)) {
            $tree.Items.Add($item) | Out-Null
        } else {
            $byDepth[$depth - 1].Items.Add($item) | Out-Null
        }
        $byDepth[$depth] = $item
        foreach ($k in @($byDepth.Keys)) { if ($k -gt $depth) { $byDepth.Remove($k) } }
    }
}

$script:Ui.BtnFoldersLoad.Add_Click({
    try {
        $script:Ui.BtnFoldersLoad.IsEnabled = $false
        Start-Busy "Lecture de l'arborescence Outlook..."
        $tmpOut = Join-Path $env:TEMP "karbone-folders-list.json"
        Push-Location $Roots.TriRoot
        & $State.Prereq.NodeExe (Join-Path $Roots.TriRoot "scripts\setup-folders.mjs") --list-json ("--out-json=" + $tmpOut)
        $code = $LASTEXITCODE
        Pop-Location
        if ($code -ne 0) { throw "setup-folders --list-json a echoue (code $code)" }
        if (-not (Test-Path $tmpOut)) { throw "Fichier JSON dossiers non ecrit ($tmpOut)" }
        $State.FoldersJson = (Get-Content $tmpOut -Raw -Encoding UTF8) | ConvertFrom-Json
        if (-not $State.FoldersJson.folders) { throw "Aucun dossier dans la reponse Outlook." }
        Add-FolderNodes @($State.FoldersJson.folders)
        $script:Ui.BtnFoldersApply.IsEnabled = $true
        $count = @($State.FoldersJson.folders).Count
        Add-Log ("Arborescence chargee ($count dossiers).")
        Stop-Busy
        Set-Banner -Kind info -Text "Sélectionnez le dossier qui reçoit les candidatures, puis créez les dossiers de tri."
    } catch {
        Add-Log ("ERREUR dossiers : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
    } finally {
        $script:Ui.BtnFoldersLoad.IsEnabled = $true
    }
})

$script:Ui.FoldersTree.Add_SelectedItemChanged({
    $sel = $script:Ui.FoldersTree.SelectedItem
    if ($sel -and $sel.Tag) {
        $script:Ui.FoldersPick.Text = "Dossier source : " + $sel.Tag.path
    }
})

$script:Ui.BtnFoldersApply.Add_Click({
    try {
        $sel = $script:Ui.FoldersTree.SelectedItem
        if (-not $sel -or -not $sel.Tag) { throw "Selectionnez un dossier source dans l'arborescence." }
        $source = $sel.Tag
        $srcPath = [string]$source.path
        # La boite de reception seule ne contient pas les CV : ils arrivent dans Recrutement.
        if ($srcPath -match '(?i)^(bo[iî]te de r[eé]ception|inbox)$' -or
            ([int]$source.depth -eq 0 -and $srcPath -notmatch '(?i)recrutement')) {
            throw "Choisissez le dossier « Recrutement » (pas la boîte de réception). Les CV y arrivent ; le tri ne scanne pas les sous-dossiers."
        }
        $script:Ui.BtnFoldersApply.IsEnabled = $false
        Start-Busy "Création des dossiers de tri..."
        $State.SelectedSource = $source
        $tmp = Join-Path $env:TEMP "karbone-folders-apply.json"
        $also = @()
        if ($State.Modules.boond -or $State.Modules.cr) {
            $also += (Join-Path $Roots.BoondRoot "data\outlook-folders.json")
        }
        $spec = @{
            source_path = $srcPath
            source_id   = [string]$source.id
            create_dest = $true
            also_write  = $also
        }
        Write-JsonFile $tmp $spec 5
        Push-Location $Roots.TriRoot
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        $applyOut = & $State.Prereq.NodeExe (Join-Path $Roots.TriRoot "scripts\setup-folders.mjs") ("--apply-json=" + $tmp) 2>&1 | Out-String
        $code = $LASTEXITCODE
        $ErrorActionPreference = $prevEap
        Pop-Location
        if ($code -ne 0) { throw ("setup-folders a echoue: " + $applyOut.Trim()) }
        if ($State.Modules.boond -or $State.Modules.cr) {
            $triFolders = Join-Path $Roots.TriRoot "data\outlook-folders.json"
            if (Test-Path $triFolders) {
                New-Item -ItemType Directory -Force -Path (Join-Path $Roots.BoondRoot "data") | Out-Null
                Copy-Item $triFolders (Join-Path $Roots.BoondRoot "data\outlook-folders.json") -Force
            }
        }
        Add-Log ("Dossiers configures : " + $source.path)
        $State.Completed["folders"] = $true
        Stop-Busy
        Set-Banner -Kind ok -Text ("Dossiers de tri prêts sous « {0} »." -f $source.path)
        Set-NextEnabled $true
    } catch {
        Add-Log ("ERREUR apply : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
    } finally {
        $script:Ui.BtnFoldersApply.IsEnabled = ($null -ne $State.FoldersJson)
    }
})

# -------------------------------------------------------- 6. vivier & regles

function Get-DefaultSchools {
    $fallback = @(
        "Polytechnique", "CentraleSupélec", "Centrale", "Centrale Lyon", "Centrale Nantes",
        "Centrale Lille", "Centrale Marseille", "Mines", "Mines Paris", "Mines Nancy",
        "Mines Saint-Étienne", "Ponts", "Télécom Paris", "Télécom SudParis", "IMT Atlantique",
        "Arts et Métiers", "ENSAE", "ENSTA", "ISAE-SUPAERO", "Grenoble INP", "ENSEEIHT",
        "INSA Lyon", "INSA", "UTT", "ENAC", "Dauphine", "GEM", "ESSEC", "Audencia", "ESCP", "HEC"
    )
    # Mots/compétences qui se retrouvent parfois par erreur dans preferred_schools.
    $junk = [System.Collections.Generic.HashSet[string]]::new(
        [string[]]@(
            "python", "sql", "amoa", "moa", "chef de projet", "systeme d information",
            "systemes d information", "banque", "assurance", "industrie", "cv",
            "candidature", "candidat", "candidate", "curriculum", "postule", "poste",
            "recrutement", "spontanée", "spontanee"
        ),
        [System.StringComparer]::OrdinalIgnoreCase
    )

    $yamlPath = Join-Path $Roots.TriRoot "config\recruitment-rules.yaml"
    $schools = New-Object System.Collections.Generic.List[string]
    if (Test-Path $yamlPath) {
        $raw = Get-Content $yamlPath -Raw -Encoding UTF8
        # Uniquement le bloc manual.preferred_schools (pas auto.*).
        if ($raw -match "(?ms)manual:\s.*?preferred_schools:\s*((?:\s*-\s*.+\r?\n)+)") {
            [regex]::Matches($Matches[1], "-\s*(.+)") | ForEach-Object {
                $name = $_.Groups[1].Value.Trim().Trim("'`"")
                if (-not $name) { return }
                if ($name -match '\d{2}:\d{2}:\d{2}') { return }  # horodatage corrompu
                if ($junk.Contains($name)) { return }
                [void]$schools.Add($name)
            }
        }
    }
    if ($schools.Count -eq 0) {
        $fallback | ForEach-Object { [void]$schools.Add($_) }
    }
    return @($schools | Select-Object -Unique)
}

function Sync-RulesModeUi {
    $u = $script:Ui
    $configure = [bool]$u.RuleModeConfigure.IsChecked
    $import = [bool]$u.RuleModeImport.IsChecked
    $u.ImportRow.IsEnabled = $import
    $u.RulesManualPanel.Visibility = if ($configure) {
        [System.Windows.Visibility]::Visible
    } else {
        [System.Windows.Visibility]::Collapsed
    }
}

function Enter-StepRules {
    $list = $script:Ui.SchoolsHost
    $list.Children.Clear()
    foreach ($s in (Get-DefaultSchools)) {
        $cb = New-Object System.Windows.Controls.CheckBox
        $cb.Style = Get-Res "SoftCheckBox"
        $cb.Content = $s
        $cb.IsChecked = $true
        $list.Children.Add($cb) | Out-Null
    }
    Sync-RulesModeUi
    Set-NextEnabled ([bool]$State.Completed["rules"])
}

$script:Ui.SliderReject.Add_ValueChanged({
    $script:Ui.LblRejectValue.Text = [string][int]$script:Ui.SliderReject.Value
})
$script:Ui.SliderContact.Add_ValueChanged({
    $script:Ui.LblContactValue.Text = [string][int]$script:Ui.SliderContact.Value
})

$script:Ui.RuleModeImport.Add_Checked({ Sync-RulesModeUi })
$script:Ui.RuleModeConfigure.Add_Checked({ Sync-RulesModeUi })
$script:Ui.RuleModeSeed.Add_Checked({ Sync-RulesModeUi })
$script:Ui.RuleModeImport.Add_Unchecked({ Sync-RulesModeUi })
$script:Ui.RuleModeConfigure.Add_Unchecked({ Sync-RulesModeUi })
$script:Ui.RuleModeSeed.Add_Unchecked({ Sync-RulesModeUi })

$script:Ui.BtnBrowseImport.Add_Click({
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = "Dossier contenant les CV PDF de reference"
    if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        $script:Ui.TxtImportPath.Text = $dlg.SelectedPath
    }
})

$script:Ui.BtnSaveRules.Add_Click({
    $u = $script:Ui
    try {
        $u.BtnSaveRules.IsEnabled = $false
        Start-Busy "Enregistrement des règles..."
        $py = Join-Path $Roots.TriRoot ".venv\Scripts\python.exe"
        if (-not (Test-Path $py)) { $py = $State.Prereq.PythonExe }

        if ($u.RuleModeSeed.IsChecked) {
            $State.VivierMode = "seed"
            $seed = Join-Path $Roots.TriRoot "data\reference-index.seed.json"
            $index = Join-Path $Roots.TriRoot "data\reference-index.json"
            if ((Test-Path $seed) -and -not (Test-Path $index)) {
                Push-Location $Roots.TriRoot
                & $py -m src.agent learn 2>&1 | Out-Null
                Pop-Location
            }
            Add-Log "Mode seed Karbone applique."
        } elseif ($u.RuleModeImport.IsChecked) {
            $State.VivierMode = "import"
            $src = $u.TxtImportPath.Text
            if (-not $src -or -not (Test-Path $src)) { throw "Choisissez un dossier de CV PDF." }
            $dest = Join-Path $Roots.TriRoot "data\reference-cvs\vivier"
            New-Item -ItemType Directory -Force -Path $dest | Out-Null
            Copy-Item (Join-Path $src "*.pdf") $dest -Force -ErrorAction SilentlyContinue
            Push-Location $Roots.TriRoot
            & $py -m src.agent learn 2>&1 | Out-Null
            $tmp = Join-Path $env:TEMP "karbone-init-rules.json"
            Write-JsonFile $tmp @{} 3
            $out = & $py -m src.agent init-rules ("--from-json=" + $tmp) --accept-suggested-schools 2>&1 | Out-String
            Pop-Location
            if ($LASTEXITCODE -ne 0) { throw ("init-rules a echoue: " + $out) }
            Add-Log "CV importes + learn (ecoles suggerees acceptees)."
        } else {
            $State.VivierMode = "configure"
            $schools = @()
            foreach ($cb in $u.SchoolsHost.Children) {
                if ($cb.IsChecked) { $schools += [string]$cb.Content }
            }
            if ($schools.Count -eq 0) { throw "Cochez au moins une ecole cible." }
            $payload = @{
                preferred_schools = $schools
                thresholds = @{ reject = [int]$u.SliderReject.Value; contact = [int]$u.SliderContact.Value }
                excluded_keywords = @($u.TxtExcluded.Text -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ })
                required_keywords = @($u.TxtRequired.Text -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ })
            }
            $tmp = Join-Path $env:TEMP "karbone-init-rules.json"
            Write-JsonFile $tmp $payload 5
            Push-Location $Roots.TriRoot
            $out = & $py -m src.agent init-rules ("--from-json=" + $tmp) 2>&1 | Out-String
            Pop-Location
            if ($LASTEXITCODE -ne 0) { throw ("init-rules a echoue: " + $out) }
            Add-Log ("YAML manual enregistre (" + $schools.Count + " ecoles).")
        }
        $State.Completed["rules"] = $true
        Stop-Busy
        Set-Banner -Kind ok -Text "Règles de filtrage prêtes avant la première passe de tri."
        Set-NextEnabled $true
    } catch {
        Add-Log ("ERREUR vivier : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
        Set-NextEnabled ([bool]$State.Completed["rules"])
    } finally {
        $u.BtnSaveRules.IsEnabled = $true
    }
})

# -------------------------------------------------------------- 7. boond

function Enter-StepBoond {
    if ($State.BoondLogin) { $script:Ui.TxtBoondLogin.Text = $State.BoondLogin }
    Set-NextEnabled ([bool]$State.Completed["boond"])
}

$script:Ui.BtnBoondTest.Add_Click({
    $u = $script:Ui
    try {
        $u.BtnBoondTest.IsEnabled = $false
        $login = $u.TxtBoondLogin.Text.Trim()
        $pass = $u.TxtBoondPassword.Password
        if (-not $login -or -not $pass) { throw "Renseignez login et mot de passe." }
        Start-Busy "Test de la connexion Boond..."
        $State.BoondLogin = $login
        Write-JsonFile (Join-Path $Roots.BoondRoot "data\boond-credentials.json") `
            @{ auth = "basic"; login = $login; password = $pass }
        $py = Join-Path $Roots.BoondRoot ".venv\Scripts\python.exe"
        Push-Location $Roots.BoondRoot
        $out = & $py -m src.cli test-connection 2>&1 | Out-String
        Pop-Location
        if ($LASTEXITCODE -ne 0) { throw ("test-connection echoue: " + $out) }
        Add-Log "Boond OK."
        $State.BoondConnected = $true
        $State.Completed["boond"] = $true
        Stop-Busy
        Set-Banner -Kind ok -Text "Connexion Boond réussie."
        Set-NextEnabled $true
    } catch {
        Add-Log ("ERREUR Boond : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
        Set-NextEnabled ([bool]$State.Completed["boond"])
    } finally {
        $u.BtnBoondTest.IsEnabled = $true
    }
})

$script:Ui.BtnBoondSkip.Add_Click({
    $State.BoondConnected = $false
    $State.Completed["boond"] = $true
    Add-Log "Identifiants Boond remis a plus tard."
    Set-Banner -Kind warn -Text "Le module Boond sera installé mais inactif jusqu'à ce que vous renseigniez les identifiants dans data/boond-credentials.json."
    Set-NextEnabled $true
})

# ----------------------------------------------------------------- 8. echanges mail

function Enter-StepEchanges { Set-NextEnabled $true }

# ----------------------------------------------------------------- 9. CR (parcours guidé)

function Get-CrCredentialsPath {
    return (Join-Path $Roots.BoondRoot "data\cr-credentials.json")
}

function Read-CrCredentialsDoc {
    $path = Get-CrCredentialsPath
    if (-not (Test-Path $path)) { return $null }
    try {
        return (Get-Content $path -Raw -Encoding UTF8).TrimStart([char]0xFEFF) | ConvertFrom-Json
    } catch { return $null }
}

function Merge-CrCredentialsDoc {
    param([hashtable]$Patch)
    $path = Get-CrCredentialsPath
    New-Item -ItemType Directory -Force -Path (Split-Path $path) | Out-Null
    $doc = Read-CrCredentialsDoc
    if ($null -eq $doc) {
        $doc = [pscustomobject]@{
            enabled = $true
            min_delay_minutes = 75
            onenote = @{ section_name = "Recrutement" }
            gemini = @{ api_key = ""; model = "gemini-3.6-flash" }
            graph = @{
                tenant_id = "common"; client_id = ""; client_secret = ""
                refresh_token = ""; scope = "offline_access Notes.Read User.Read"
            }
        }
    }
    if ($Patch.ContainsKey("enabled")) { $doc.enabled = [bool]$Patch.enabled }
    if ($Patch.ContainsKey("gemini_api_key")) {
        if (-not $doc.gemini) { $doc | Add-Member -NotePropertyName gemini -NotePropertyValue ([pscustomobject]@{}) -Force }
        $g = @{ api_key = [string]$Patch.gemini_api_key; model = "gemini-3.6-flash" }
        if ($doc.gemini.model) { $g.model = [string]$doc.gemini.model }
        $doc.gemini = $g
    }
    if ($Patch.ContainsKey("client_id") -or $Patch.ContainsKey("client_secret") -or $Patch.ContainsKey("tenant_id") -or $Patch.ContainsKey("refresh_token")) {
        $graph = @{
            tenant_id = "common"
            client_id = ""
            client_secret = ""
            refresh_token = ""
            scope = "offline_access Notes.Read User.Read"
        }
        if ($doc.graph) {
            if ($doc.graph.tenant_id) { $graph.tenant_id = [string]$doc.graph.tenant_id }
            if ($doc.graph.client_id) { $graph.client_id = [string]$doc.graph.client_id }
            if ($doc.graph.client_secret) { $graph.client_secret = [string]$doc.graph.client_secret }
            if ($doc.graph.refresh_token) { $graph.refresh_token = [string]$doc.graph.refresh_token }
            if ($doc.graph.scope) { $graph.scope = [string]$doc.graph.scope }
        }
        if ($Patch.ContainsKey("tenant_id") -and $Patch.tenant_id) { $graph.tenant_id = [string]$Patch.tenant_id }
        if ($Patch.ContainsKey("client_id")) { $graph.client_id = [string]$Patch.client_id }
        if ($Patch.ContainsKey("client_secret")) { $graph.client_secret = [string]$Patch.client_secret }
        if ($Patch.ContainsKey("refresh_token")) { $graph.refresh_token = [string]$Patch.refresh_token }
        $doc.graph = $graph
    }
    if (-not $doc.onenote) { $doc.onenote = @{ section_name = "Recrutement" } }
    Write-JsonFile $path $doc
    return $doc
}

function Set-CrOptionalImage([System.Windows.Controls.Image]$Img, [string]$FileName) {
    if ($null -eq $Img) { return }
    $path = Join-Path $PSScriptRoot ("ui\assets\cr\" + $FileName)
    if (-not (Test-Path -LiteralPath $path)) {
        $Img.Visibility = "Collapsed"
        $Img.Source = $null
        return
    }
    try {
        $bmp = New-Object System.Windows.Media.Imaging.BitmapImage
        $bmp.BeginInit()
        $bmp.CacheOption = [System.Windows.Media.Imaging.BitmapCacheOption]::OnLoad
        $bmp.UriSource = [Uri]::new($path)
        $bmp.EndInit()
        $bmp.Freeze()
        $Img.Source = $bmp
        $Img.Visibility = "Visible"
    } catch {
        $Img.Visibility = "Collapsed"
        $Img.Source = $null
    }
}

function Update-CrProgressBadges {
    $active = [int]$State.CrSubStep
    for ($i = 1; $i -le 4; $i++) {
        $badge = $script:Ui["CrBadge$i"]
        if ($null -eq $badge) { continue }
        if ($i -eq $active) {
            $badge.Background = Get-Res "BrushAccentSoft"
            $badge.BorderBrush = Get-Res "BrushAccent"
            $badge.BorderThickness = Th 1 1 1 1
        } elseif ($i -lt $active) {
            $badge.Background = Get-Res "BrushSuccessSoft"
            $badge.BorderBrush = Get-Res "BrushSuccess"
            $badge.BorderThickness = Th 1 1 1 1
        } else {
            $badge.Background = Get-Res "BrushSurfaceAlt"
            $badge.BorderBrush = Get-Res "BrushLine"
            $badge.BorderThickness = Th 1 1 1 1
        }
    }
}

function Show-CrSubStep([int]$Step) {
    if ($Step -lt 1) { $Step = 1 }
    if ($Step -gt 4) { $Step = 4 }
    $State.CrSubStep = $Step
    foreach ($i in 1..4) {
        $panel = $script:Ui["CrPanel$i"]
        if ($panel) {
            $panel.Visibility = if ($i -eq $Step) {
                [System.Windows.Visibility]::Visible
            } else {
                [System.Windows.Visibility]::Collapsed
            }
        }
    }
    $script:Ui.CrSkipEarlyRow.Visibility = if ($Step -lt 4 -and -not $State.CrOkDone) {
        [System.Windows.Visibility]::Visible
    } else {
        [System.Windows.Visibility]::Collapsed
    }
    Update-CrProgressBadges
    Set-CrOptionalImage $script:Ui.CrImg1 "step-1-gemini.png"
    Set-CrOptionalImage $script:Ui.CrImg2 "step-2-azure-app.png"
    Set-CrOptionalImage $script:Ui.CrImg3 "step-3-consent.png"
    if ($Step -eq 4) { Update-CrRecap }
    if ($State.CrOkDone -or $State.CrSkipped -or $script:DevPreview) {
        Set-NextEnabled $true
    } else {
        Set-NextEnabled $false
    }
}

function Update-CrRecap {
    $list = $script:Ui.CrRecapList
    $list.Children.Clear()
    $rows = @(
        @{ Ok = $State.CrOkGemini; Label = "Clé Gemini validée" },
        @{ Ok = $State.CrOkAzure;  Label = "Application Azure enregistrée" },
        @{ Ok = $State.CrOkGraph;  Label = "Connexion OneNote (refresh token)" },
        @{ Ok = $true; Label = "Section OneNote attendue : Recrutement" }
    )
    foreach ($r in $rows) {
        $tb = New-Object System.Windows.Controls.TextBlock
        $tb.Style = Get-Res "TextSmall"
        $tb.Margin = Th 0 0 0 6
        $glyph = if ($r.Ok) { [char]0x2713 } else { [char]0x25CB }
        $tb.Text = "$glyph  $($r.Label)"
        $tb.Foreground = if ($r.Ok) { Get-Res "BrushSuccess" } else { Get-Res "BrushInkMuted" }
        $list.Children.Add($tb) | Out-Null
    }
}

function Test-GeminiApiKey([string]$ApiKey) {
    if (-not $ApiKey) { throw "Saisissez la clé API Gemini." }
    $url = "https://generativelanguage.googleapis.com/v1beta/models?key=$([uri]::EscapeDataString($ApiKey))"
    $resp = Invoke-WebRequest -Uri $url -Method Get -UseBasicParsing -TimeoutSec 30
    if ($resp.StatusCode -lt 200 -or $resp.StatusCode -ge 300) {
        throw "Gemini a répondu HTTP $($resp.StatusCode)."
    }
    $json = $resp.Content | ConvertFrom-Json
    if (-not $json.models) { throw "Réponse Gemini inattendue (pas de liste de modèles)." }
    return $true
}

function Get-GraphAccessTokenFromRefresh {
    $doc = Read-CrCredentialsDoc
    if (-not $doc -or -not $doc.graph) { throw "Identifiants Azure absents." }
    $g = $doc.graph
    $clientId = [string]$g.client_id
    $clientSecret = [string]$g.client_secret
    $refresh = [string]$g.refresh_token
    $tenant = [string]$g.tenant_id
    if (-not $tenant) { $tenant = "common" }
    if (-not $clientId -or -not $clientSecret -or -not $refresh) {
        throw "client_id, client_secret ou refresh_token manquant."
    }
    $body = @{
        client_id     = $clientId
        client_secret = $clientSecret
        grant_type    = "refresh_token"
        refresh_token = $refresh
        scope         = "offline_access Notes.Read User.Read"
    }
    $tokenUrl = "https://login.microsoftonline.com/$([uri]::EscapeDataString($tenant))/oauth2/v2.0/token"
    $tokenRes = Invoke-RestMethod -Uri $tokenUrl -Method Post -Body $body -ContentType "application/x-www-form-urlencoded" -TimeoutSec 45
    if (-not $tokenRes.access_token) { throw "Pas d'access_token dans la réponse Azure." }
    if ($tokenRes.refresh_token) {
        [void](Merge-CrCredentialsDoc @{ refresh_token = [string]$tokenRes.refresh_token })
        $script:Ui.TxtAzureRefreshToken.Password = [string]$tokenRes.refresh_token
    }
    return [string]$tokenRes.access_token
}

function Test-GraphMe([string]$AccessToken) {
    $headers = @{ Authorization = "Bearer $AccessToken" }
    $me = Invoke-RestMethod -Uri "https://graph.microsoft.com/v1.0/me" -Headers $headers -TimeoutSec 30
    return ($me.displayName, $me.userPrincipalName | Where-Object { $_ } | Select-Object -First 1)
}

function Test-OneNoteRecrutementSection([string]$AccessToken) {
    $headers = @{ Authorization = "Bearer $AccessToken" }
    $url = "https://graph.microsoft.com/v1.0/me/onenote/sections?`$select=displayName,id&`$top=50"
    $resp = Invoke-RestMethod -Uri $url -Headers $headers -TimeoutSec 45
    $names = @($resp.value | ForEach-Object { [string]$_.displayName })
    $hit = $names | Where-Object { $_ -eq "Recrutement" } | Select-Object -First 1
    return @{ Found = [bool]$hit; Names = $names }
}

function Complete-CrSkip {
    $State.CrSkipped = $true
    $State.CrOkDone = $true
    $State.Completed["cr"] = $true
    [void](Merge-CrCredentialsDoc @{ enabled = $false })
    Add-Log "CR : configuration remise a plus tard."
    Set-Banner -Kind warn -Text "Le compte-rendu auto restera inactif jusqu'à ce que vous terminiez ces étapes (ou data/cr-credentials.json)."
    Set-NextEnabled $true
}

function Enter-StepCr {
    if (-not $Roots.BoondOk) {
        Set-Banner -Kind warn -Text "Projet Boond absent : étape CR indisponible."
        Set-NextEnabled $true
        return
    }
    $doc = Read-CrCredentialsDoc
    if ($doc) {
        if ($doc.gemini -and $doc.gemini.api_key) {
            $script:Ui.TxtGeminiKey.Password = [string]$doc.gemini.api_key
        }
        if ($doc.graph) {
            if ($doc.graph.client_id) { $script:Ui.TxtAzureClientId.Text = [string]$doc.graph.client_id }
            if ($doc.graph.client_secret) { $script:Ui.TxtAzureClientSecret.Password = [string]$doc.graph.client_secret }
            if ($doc.graph.tenant_id) { $script:Ui.TxtAzureTenantId.Text = [string]$doc.graph.tenant_id }
            if ($doc.graph.refresh_token) {
                $script:Ui.TxtAzureRefreshToken.Password = [string]$doc.graph.refresh_token
                $script:Ui.BtnCrValidate3.IsEnabled = $true
            }
        }
    }
    if (-not $State.CrSubStep) { $State.CrSubStep = 1 }
    Show-CrSubStep ([int]$State.CrSubStep)
}

$script:Ui.BtnCrDoc.Add_Click({ Open-InstallDoc "docs\azure-onenote.md" })
$script:Ui.BtnCrOpenGemini.Add_Click({ Start-Process "https://aistudio.google.com/apikey" })
$script:Ui.BtnCrOpenAzure.Add_Click({ Start-Process "https://portal.azure.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade" })

$script:Ui.BtnCrSkip.Add_Click({ Complete-CrSkip })
$script:Ui.BtnCrSkipEarly.Add_Click({ Complete-CrSkip })

$script:Ui.BtnCrBack2.Add_Click({ Show-CrSubStep 1 })
$script:Ui.BtnCrBack3.Add_Click({ Show-CrSubStep 2 })
$script:Ui.BtnCrBack4.Add_Click({ Show-CrSubStep 3 })

$script:Ui.BtnCrValidate1.Add_Click({
    $u = $script:Ui
    try {
        $u.BtnCrValidate1.IsEnabled = $false
        Start-Busy "Vérification de la clé Gemini..."
        $key = $u.TxtGeminiKey.Password.Trim()
        [void](Test-GeminiApiKey $key)
        [void](Merge-CrCredentialsDoc @{ enabled = $true; gemini_api_key = $key })
        $State.CrOkGemini = $true
        Add-Log "CR : clé Gemini validée."
        Stop-Busy
        Set-Banner -Kind ok -Text "Clé Gemini acceptée. Passez à l'application Azure."
        Show-CrSubStep 2
    } catch {
        Add-Log ("ERREUR Gemini : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
        Set-NextEnabled ($State.CrOkDone -or $State.CrSkipped -or $script:DevPreview)
    } finally {
        $u.BtnCrValidate1.IsEnabled = $true
    }
})

$script:Ui.BtnCrValidate2.Add_Click({
    $u = $script:Ui
    try {
        $u.BtnCrValidate2.IsEnabled = $false
        Start-Busy "Enregistrement des identifiants Azure..."
        $clientId = $u.TxtAzureClientId.Text.Trim()
        $clientSecret = $u.TxtAzureClientSecret.Password.Trim()
        $tenantId = $u.TxtAzureTenantId.Text.Trim()
        if (-not $tenantId) { $tenantId = "common" }
        if (-not $clientId) { throw "Saisissez le client_id (ID d'application)." }
        if (-not $clientSecret) { throw "Saisissez le client_secret." }
        if ($clientId -notmatch '^[0-9a-fA-F-]{36}$') {
            throw "Le client_id doit être un GUID (ID d'application Azure)."
        }
        [void](Merge-CrCredentialsDoc @{
            enabled = $true
            client_id = $clientId
            client_secret = $clientSecret
            tenant_id = $tenantId
        })
        $State.CrOkAzure = $true
        Add-Log "CR : identifiants Azure enregistrés."
        Stop-Busy
        Set-Banner -Kind ok -Text "Identifiants Azure enregistrés. Connectez-vous à Microsoft pour obtenir le refresh token."
        Show-CrSubStep 3
    } catch {
        Add-Log ("ERREUR Azure : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
        Set-NextEnabled ($State.CrOkDone -or $State.CrSkipped -or $script:DevPreview)
    } finally {
        $u.BtnCrValidate2.IsEnabled = $true
    }
})

$script:Ui.BtnCrConnectMs.Add_Click({
    $u = $script:Ui
    try {
        $u.BtnCrConnectMs.IsEnabled = $false
        Start-Busy "Connexion Microsoft — validez dans le navigateur (jusqu'à 5 min)..."
        if (-not $State.Prereq) {
            $State.Prereq = Test-Prerequisites -InstallRoot $InstallRoot
            Use-RuntimePath $State.Prereq
        }
        $node = $State.Prereq.NodeExe
        if (-not $node -or -not (Test-Path $node)) { throw "Node.js introuvable. Préparez l'environnement d'abord." }
        $scriptPath = Join-Path $Roots.BoondRoot "scripts\get-onenote-refresh-token.mjs"
        if (-not (Test-Path $scriptPath)) { throw "Script OAuth introuvable : $scriptPath" }
        # Le script lit/écrit data/cr-credentials.json — déjà peuplé à l'étape 2.
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = $node
        $psi.Arguments = "`"$scriptPath`""
        $psi.WorkingDirectory = $Roots.BoondRoot
        $psi.UseShellExecute = $false
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.CreateNoWindow = $true
        $proc = [System.Diagnostics.Process]::Start($psi)
        if (-not $proc.WaitForExit(320000)) {
            try { $proc.Kill() } catch { }
            throw "Timeout 5 min — aucun consentement reçu dans le navigateur."
        }
        $stdout = $proc.StandardOutput.ReadToEnd()
        $stderr = $proc.StandardError.ReadToEnd()
        if ($proc.ExitCode -ne 0) {
            $msg = ($stderr + "`n" + $stdout).Trim()
            if (-not $msg) { $msg = "Code sortie $($proc.ExitCode)" }
            throw $msg
        }
        $doc = Read-CrCredentialsDoc
        $rt = if ($doc -and $doc.graph) { [string]$doc.graph.refresh_token } else { "" }
        if (-not $rt) { throw "Aucun refresh_token écrit après la connexion." }
        $u.TxtAzureRefreshToken.Password = $rt
        $u.BtnCrValidate3.IsEnabled = $true
        $State.CrOkGraph = $true
        Add-Log "CR : refresh token OneNote obtenu."
        if ($stdout) { Add-Log ($stdout.Trim() -split "`n" | Select-Object -Last 3 | Out-String).Trim() }
        Stop-Busy
        Set-Banner -Kind ok -Text "Connexion Microsoft réussie. Validez cette étape pour continuer."
    } catch {
        Add-Log ("ERREUR OAuth OneNote : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
    } finally {
        $u.BtnCrConnectMs.IsEnabled = $true
        Set-NextEnabled ($State.CrOkDone -or $State.CrSkipped -or $script:DevPreview)
    }
})

$script:Ui.BtnCrValidate3.Add_Click({
    $u = $script:Ui
    try {
        $u.BtnCrValidate3.IsEnabled = $false
        Start-Busy "Vérification Graph /me..."
        $token = Get-GraphAccessTokenFromRefresh
        $who = Test-GraphMe $token
        $State.CrOkGraph = $true
        Add-Log ("CR : Graph OK ($who).")
        Stop-Busy
        Set-Banner -Kind ok -Text ("Connecté : {0}" -f $who)
        Show-CrSubStep 4
    } catch {
        Add-Log ("ERREUR Graph : " + $_.Exception.Message)
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
        Set-NextEnabled ($State.CrOkDone -or $State.CrSkipped -or $script:DevPreview)
    } finally {
        $u.BtnCrValidate3.IsEnabled = $true
    }
})

$script:Ui.BtnCrTestOneNote.Add_Click({
    try {
        Start-Busy "Lecture des sections OneNote..."
        $token = Get-GraphAccessTokenFromRefresh
        $res = Test-OneNoteRecrutementSection $token
        Stop-Busy
        if ($res.Found) {
            Set-Banner -Kind ok -Text "Section OneNote « Recrutement » trouvée."
            Add-Log "CR : section Recrutement OK."
        } else {
            $sample = ($res.Names | Select-Object -First 8) -join ", "
            Set-Banner -Kind warn -Text ("Section « Recrutement » introuvable. Créez-la dans OneNote. Sections vues : {0}" -f $(if ($sample) { $sample } else { "(aucune)" }))
            Add-Log "CR : section Recrutement absente."
        }
        Update-CrRecap
    } catch {
        Stop-Busy
        Set-Banner -Kind error -Text $_.Exception.Message
        Add-Log ("ERREUR OneNote : " + $_.Exception.Message)
    } finally {
        Set-NextEnabled ($State.CrOkDone -or $State.CrSkipped -or $script:DevPreview)
    }
})

$script:Ui.BtnCrFinish.Add_Click({
    try {
        [void](Merge-CrCredentialsDoc @{ enabled = $true })
        $State.CrOkDone = $true
        $State.CrSkipped = $false
        $State.Completed["cr"] = $true
        Add-Log "CR : configuration terminée."
        Set-Banner -Kind ok -Text "Compte-rendu auto prêt. Vous pouvez continuer l'installation."
        Set-NextEnabled $true
        $script:Ui.CrSkipEarlyRow.Visibility = "Collapsed"
    } catch {
        Set-Banner -Kind error -Text $_.Exception.Message
    }
})

function Save-CrCredentials {
    if (-not ($Roots.BoondOk)) { return }
    $crPath = Get-CrCredentialsPath
    if (-not $State.Modules.cr) {
        $existing = Read-CrCredentialsDoc
        if ($existing) {
            $existing.enabled = $false
            Write-JsonFile $crPath $existing
        } else {
            Write-JsonFile $crPath @{ enabled = $false }
        }
        return
    }
    if ($State.CrSkipped) {
        [void](Merge-CrCredentialsDoc @{ enabled = $false })
        Add-Log "CR : laisse en attente (config plus tard)."
        return
    }
    if ($State.CrOkDone -or (Test-Path $crPath)) {
        # Identifiants déjà écrits au fil des sous-étapes.
        $doc = Read-CrCredentialsDoc
        if ($doc -and $State.CrOkDone) {
            $doc.enabled = $true
            Write-JsonFile $crPath $doc
            Add-Log "CR Gemini configure."
        }
        return
    }
    # Parcours non terminé : ne pas écraser un fichier existant.
    if (Test-Path $crPath) {
        Add-Log "CR : parcours incomplet — fichier existant conserve."
    } else {
        Write-JsonFile $crPath @{
            enabled = $true; min_delay_minutes = 75
            onenote = @{ section_name = "Recrutement" }
            gemini = @{ api_key = ""; model = "gemini-3.6-flash" }
            graph = @{
                tenant_id = "common"; client_id = ""; client_secret = ""
                refresh_token = ""; scope = "offline_access Notes.Read User.Read"
            }
        }
        Add-Log "CR Gemini active mais cles manquantes — a renseigner via l'assistant."
    }
}

# --------------------------------------------------------------- 9. termine

function Install-SelectedSchedulers {
    $State.SchedulersDone = @()
    if (-not $State.InstallSchedulers) {
        Add-Log "Taches planifiees non installees (automatisation desactivee)."
        return
    }
    $wanted = @()
    if ($State.Modules.tri)    { $wanted += "Tri" }
    if ($State.Modules.vivier) { $wanted += "Vivier" }
    if ($State.Modules.boond)  { $wanted += "Boond" }
    if ($wanted.Count -eq 0) {
        Add-Log "Aucun module a automatiser."
        return
    }
    try {
        # install-scheduler.ps1 du projet Tri gere les trois taches (dont Karbone-Boond-Push).
        $schedScript = Join-Path $Roots.TriRoot "scripts\install-scheduler.ps1"
        # -Command et non -File : en mode -File, « -Modules Tri,Boond » arriverait
        # comme une seule chaine et serait rejete par le ValidateSet.
        $invoke = "& '{0}' -Modules {1}" -f $schedScript.Replace("'", "''"), ($wanted -join ",")
        $psArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", $invoke)
        & powershell @psArgs | Out-Null
        $State.SchedulersDone = $wanted
        Add-Log ("Taches planifiees installees : " + ($wanted -join ", "))
    } catch {
        Add-Log ("Warn scheduler : " + $_.Exception.Message)
    }
}

function Enter-StepDone {
    if (-not $State.Completed["done"]) {
        Start-Busy "Finalisation..."
        try {
            Save-CrCredentials
        } catch {
            Add-Log ("Warn CR : " + $_.Exception.Message)
        }
        Install-SelectedSchedulers
        Stop-Busy
        $State.Completed["done"] = $true
    }

    $m = $State.Modules
    $labels = @{ tri = "Tri des CV"; vivier = "Vivier & apprentissage"
                 boond = "Upload Boond"; echanges = "Échanges mail"; cr = "Compte-rendu automatisé" }
    $on = @("tri", "vivier", "boond", "echanges", "cr") | Where-Object { $m[$_] } | ForEach-Object { $labels[$_] }
    $off = @("tri", "vivier", "boond", "echanges", "cr") | Where-Object { -not $m[$_] } | ForEach-Object { $labels[$_] }

    $script:Ui.DoneTitle.Text = "Installation terminée"
    $script:Ui.DoneSubtitle.Text = if ($on.Count -eq 1) {
        "1 module actif sur ce poste."
    } else {
        "{0} modules actifs sur ce poste." -f $on.Count
    }

    $sum = $script:Ui.DoneSummary
    $sum.Children.Clear()
    $sum.Children.Add((New-SummaryRow "Modules actifs" ($on -join " · "))) | Out-Null
    if ($off.Count -gt 0) {
        $sum.Children.Add((New-SummaryRow "Non installés" ($off -join " · "))) | Out-Null
    }
    $schedText = if ($State.SchedulersDone.Count -gt 0) {
        ($State.SchedulersDone | ForEach-Object { "Karbone-" + $_ }) -join " · "
    } else {
        "aucune (lancement manuel)"
    }
    $sum.Children.Add((New-SummaryRow "Tâches planifiées" $schedText)) | Out-Null
    if ($m.tri -or $m.boond) {
        $srcPath = if ($State.SelectedSource) { $State.SelectedSource.path } else { "(non défini)" }
        $sum.Children.Add((New-SummaryRow "Dossier source" $srcPath)) | Out-Null
    }
    if ($m.tri) {
        $sum.Children.Add((New-SummaryRow "Mode vivier" $State.VivierMode)) | Out-Null
        $sum.Children.Add((New-SummaryRow "Projet Tri" $Roots.TriRoot)) | Out-Null
    }
    if ($m.boond -or $m.cr) {
        $boondState = if ($State.BoondConnected) { $Roots.BoondRoot } else { $Roots.BoondRoot + "  (identifiants à renseigner)" }
        $sum.Children.Add((New-SummaryRow "Projet Boond" $boondState)) | Out-Null
    }
    $sum.Children.Add((New-SummaryRow "Documentation" "docs\installation.md")) | Out-Null

    Set-Banner -Kind ok -Text "Tout est en place. Laissez le tri tourner et répondez aux candidats pour enrichir votre vivier."
    Set-NextEnabled $true
}

$script:Ui.BtnOpenFolder.Add_Click({ Start-Process explorer.exe $global:KarboneWizard.InstallRoot })
$script:Ui.BtnOpenDoc.Add_Click({ Open-InstallDoc "docs\installation.md" })

# --------------------------------------------------------------- navigation

$script:Ui.BtnPrereqReload.Add_Click({ Enter-StepEnv })
$script:Ui.BtnDlNode.Add_Click({ Start-Process "https://nodejs.org/" })
$script:Ui.BtnDlPython.Add_Click({ Start-Process "https://www.python.org/downloads/" })
$script:Ui.BtnClose.Add_Click({ $script:Window.Close() })

foreach ($toggle in @($script:Ui.ModTri, $script:Ui.ModVivier, $script:Ui.ModBoond, $script:Ui.ModEchanges, $script:Ui.ModCr)) {
    $toggle.Add_Checked({ Sync-ModuleCards })
    $toggle.Add_Unchecked({ Sync-ModuleCards })
}

$script:Ui.BtnBack.Add_Click({
    if ($State.StepIndex -le 0) { return }
    $State.StepIndex--
    Show-CurrentStep
})

$script:Ui.BtnNext.Add_Click({
    $flow = Get-WizardFlow
    if ($State.StepIndex -ge ($flow.Count - 1)) { $script:Window.Close(); return }
    if ($flow[$State.StepIndex] -eq "modules") {
        Save-ModuleSelection
        $flow = Get-WizardFlow
        $envIdx = [array]::IndexOf([string[]]$flow, "env")
        if ($envIdx -lt 0) { $envIdx = 1 }
        $State.StepIndex = $envIdx
        if ($State.MaxReached -lt $envIdx) { $State.MaxReached = $envIdx }
        if ($State.MaxReached -ge $flow.Count) { $State.MaxReached = $flow.Count - 1 }
        Show-CurrentStep
        return
    }
    $State.StepIndex++
    Show-CurrentStep
})

# --------------------------------------------------------------- demarrage

$wa0 = [System.Windows.SystemParameters]::WorkArea
Add-Log ("UI WPF | zone utile {0}x{1} | fenetre {2}x{3}" -f [int]$wa0.Width, [int]$wa0.Height, [int]$script:Window.Width, [int]$script:Window.Height)
Add-Log ("Racine install : " + $InstallRoot)
Add-Log ("Tri   : " + $Roots.TriRoot + "  ok=" + $Roots.TriOk)
Add-Log ("Boond : " + $Roots.BoondRoot + "  ok=" + $Roots.BoondOk)
if ($script:DevPreview) {
    $State.MaxReached = (Get-WizardFlow).Count - 1
    $script:Ui.SidebarSubtitle.Text = "Aperçu UI (dev)"
    $script:Window.Title = "Karbone Recrutement — Aperçu UI (dev)"
    Add-Log "Mode aperçu UI : tous les onglets sont cliquables."
} else {
    $script:Ui.SidebarSubtitle.Text = "Assistant d'installation"
}
Show-CurrentStep
[void]$script:Window.ShowDialog()
