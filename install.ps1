<#
  Plan-Séquence installer (Windows, ComfyUI portable).

  .\install.ps1 -ComfyRoot "D:\ComfyUI_windows_portable"

  - copies the ComfyUI extension to <ComfyRoot>\ComfyUI\custom_nodes\plan_sequence
  - installs pywebview + pystray in ComfyUI's Python (native window, tray icon)
  - copies the desktop app to <ComfyRoot>\PlanSequence
  - creates config.json from the example if there is none yet
  - puts a "Plan-Séquence" shortcut with its icon on the desktop
#>
param(
  [Parameter(Mandatory = $true)][string]$ComfyRoot
)
$ErrorActionPreference = 'Stop'
$src = $PSScriptRoot

if (-not (Test-Path (Join-Path $ComfyRoot 'python_embeded\python.exe'))) {
  throw "Ce dossier ne ressemble pas à ComfyUI portable (python_embeded\python.exe introuvable) : $ComfyRoot"
}

$node = Join-Path $ComfyRoot 'ComfyUI\custom_nodes\plan_sequence'
New-Item -ItemType Directory -Force $node | Out-Null
Copy-Item -Recurse -Force (Join-Path $src 'comfyui_node\plan_sequence\*') $node
$cfg = Join-Path $node 'config.json'
if (-not (Test-Path $cfg)) {
  Copy-Item (Join-Path $node 'config.example.json') $cfg
  Write-Host "config.json créé : renseigne-y le chemin de llama-server.exe et du modèle de texte." -ForegroundColor Yellow
}

& (Join-Path $ComfyRoot 'python_embeded\python.exe') -m pip install --quiet --no-warn-script-location pywebview pystray
if ($LASTEXITCODE -ne 0) { throw "Installation de pywebview / pystray impossible." }

$launcher = Join-Path $ComfyRoot 'PlanSequence'
New-Item -ItemType Directory -Force $launcher | Out-Null
Copy-Item -Force (Join-Path $src 'launcher\*') $launcher

$desk = [Environment]::GetFolderPath('Desktop')
$s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desk 'Plan-Séquence.lnk'))
$s.TargetPath = Join-Path $ComfyRoot 'python_embeded\pythonw.exe'
$s.Arguments = "`"$launcher\plan_sequence_app.pyw`""
$s.WorkingDirectory = $launcher
$s.IconLocation = "$launcher\plan-sequence.ico,0"
$s.Description = 'Plan-Séquence : studio de cinéma (récit, vidéo, images)'
$s.Save()

Write-Host "Plan-Séquence installé. Lance-le avec l'icône du Bureau." -ForegroundColor Green
