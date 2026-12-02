# Wait for the running desktop render to finish, then render the portrait (mobile) cut.
param([int]$WaitPid = 0)
$B = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
Set-Location (Split-Path $PSScriptRoot)
if ($WaitPid) { while (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue) { Start-Sleep -Seconds 20 } }
"desktop frames: " + (Get-ChildItem site\frames\desktop -Filter *.webp).Count
& $B -b render\hero.blend -P render\render_frames.py -- --range 0 419 --out site/frames/mobile --mobile --quality 80 --skip-existing 2>&1 | Select-String -Pattern "FRAME \d*99 |Error|Traceback"
"mobile frames: " + (Get-ChildItem site\frames\mobile -Filter *.webp).Count
