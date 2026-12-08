# Combined peak of every Blender process while the open scene and the worker both hold the model.
$peakAll = [long]0; $minFree = [double]99; $each = @{}
$t = Start-Process python -ArgumentList "-u","bench/heavy_panel.py" -NoNewWindow -PassThru -RedirectStandardOutput "bench/out/heavy_panel.txt" -RedirectStandardError "bench/out/heavy_panel.err"
$null = $t.Handle
while (-not $t.HasExited) {
  $sum = [long]0; Get-Process blender -ErrorAction SilentlyContinue | ForEach-Object { $sum += [long]$_.PrivateMemorySize64; $each[$_.Id] = [math]::Max([double]$each[$_.Id], [math]::Round($_.PeakPagedMemorySize64/1GB, 2)) }
  if ($sum -gt $peakAll) { $peakAll = $sum }
  $free = (Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB; if ($free -lt $minFree) { $minFree = $free }
  Start-Sleep -Milliseconds 400 }
Get-Content bench/out/heavy_panel.txt, bench/out/heavy_panel.err -Encoding utf8
"combined peak GB: $([math]::Round($peakAll/1GB,2)); per process: $($each.Values -join ', '); lowest free RAM GB: $([math]::Round($minFree,2))"
