# Register tools/law_update_local.py (law update check) in Windows Task Scheduler.
# Weekly on Monday 09:00; if the PC was off at that time, it runs at the next start (StartWhenAvailable).
# Runs as the logged-in user only (no stored password).
#   powershell -ExecutionPolicy Bypass -File tools\law_update_local_register.ps1
#   remove: Unregister-ScheduledTask -TaskName "tax-agent-law-update" -Confirm:$false
# (ASCII only: Windows PowerShell 5.1 reads BOM-less scripts in the ANSI code page.)
$ErrorActionPreference = "Stop"
$name = "tax-agent-law-update"
$root = Split-Path -Parent $PSScriptRoot
$python = (& python -c "import sys;print(sys.executable)").Trim()
$pyw = Join-Path (Split-Path $python) "pythonw.exe"
if (Test-Path $pyw) { $python = $pyw }   # no console window (a closed console kills the run)
$script = Join-Path $root "tools\law_update_local.py"
$action = New-ScheduledTaskAction -Execute $python -Argument "`"$script`"" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 9:00am
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 1)
Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings `
    -Description "tax_agent: fetch new law versions via law.go.kr API and open a GitHub PR (tools/law_update_local.py)" -Force | Out-Null
Get-ScheduledTask -TaskName $name | Get-ScheduledTaskInfo | Select-Object TaskName, NextRunTime
