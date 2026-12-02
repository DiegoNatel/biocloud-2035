# Rebuild the scene and render a few half-size test frames, then tile them into render/test/sheet.png
param([string]$Frames = "0,100,185,240,300,340,365,400", [int]$Scale = 50, [int]$Samples = 32, [switch]$NoBuild)
$ErrorActionPreference = "Continue"
$B = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
Set-Location (Split-Path $PSScriptRoot)
if (-not $NoBuild) {
  $log = & $B -b --factory-startup -P render\build_scene.py 2>&1 | Out-String
  if ($log -notmatch "SAVED") { $log -split "`n" | Select-String -Pattern "Error|Traceback|line \d+" | Select-Object -First 12; Write-Output "BUILD FAILED"; exit 1 }
  Write-Output "build ok"
}
Remove-Item render\test\f*.png -ErrorAction SilentlyContinue
& $B -b render\hero.blend -P render\render_frames.py -- --frames $Frames --out render/test --scale $Scale --samples $Samples --png 2>&1 | Select-String -Pattern "FRAME|Error|Traceback"
python render\sheet.py render\test
