$job = Start-Process python -ArgumentList "bench/run_worker.py","hand2m",$args[0],$args[1] -NoNewWindow -PassThru -RedirectStandardOutput "bench/out/heavy_$($args[0]).txt"
$null = $job.Handle; $peak = [long]0
while (-not $job.HasExited) { Get-Process blender -ErrorAction SilentlyContinue | ForEach-Object { $peak = [math]::Max([long]$peak, [long]$_.PeakPagedMemorySize64) }; Start-Sleep -Milliseconds 500 }
Get-Content "bench/out/heavy_$($args[0]).txt" -Encoding utf8; "peak memory GB: $([math]::Round($peak/1GB,2))"
