# Create the Desktop shortcut for the compiled Custom Discord RPCs app.
#
# Usage (from any folder):
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\Create-Desktop-Shortcut.ps1
#
# Optional arguments:
#   -ExePath    Path to Custom Discord RPCs.exe (default: the dist build)
#   -DesktopDir Folder for the .lnk file (default: the user's Desktop)
param(
    [string]$ExePath = "",
    [string]$DesktopDir = ""
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
if (-not $ExePath) {
    $ExePath = Join-Path $repoRoot "dist\Custom Discord RPCs\Custom Discord RPCs.exe"
}
if (-not (Test-Path -LiteralPath $ExePath -PathType Leaf)) {
    throw "App exe not found: $ExePath. Build it first (see RELEASE.md)."
}
if (-not $DesktopDir) {
    $DesktopDir = [Environment]::GetFolderPath("Desktop")
}
if (-not (Test-Path -LiteralPath $DesktopDir -PathType Container)) {
    throw "Desktop folder not found: $DesktopDir"
}

$exe = (Resolve-Path -LiteralPath $ExePath).Path
$exeDir = Split-Path -Parent $exe
$lnkPath = Join-Path $DesktopDir "Custom Discord RPCs.lnk"

$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($lnkPath)
$shortcut.TargetPath = $exe
$shortcut.WorkingDirectory = $exeDir
$shortcut.Arguments = ""
$shortcut.IconLocation = "$exe,0"
$shortcut.Description = "Custom Discord Rich Presence Manager"
$shortcut.WindowStyle = 1
$shortcut.Save()

Write-Output "Shortcut: $lnkPath"
Write-Output "Target:   $exe"
