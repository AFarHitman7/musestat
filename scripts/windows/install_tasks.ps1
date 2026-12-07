param(
    [Parameter(Mandatory = $true)][string]$Python,
    [Parameter(Mandatory = $true)][string]$Project
)

$ErrorActionPreference = "Stop"
$pythonw = $Python -replace "python\.exe$", "pythonw.exe"
if (-not (Test-Path $pythonw)) { $pythonw = $Python }

function Register-MuseStatTask {
    param(
        [string]$Name,
        [string]$Arguments,
        $Trigger,
        [string]$Description,
        [int]$RestartCount = 0,
        [string]$Execute = $Python
    )
    $action = New-ScheduledTaskAction -Execute $Execute -Argument $Arguments -WorkingDirectory $Project
    $settingsArgs = @{
        StartWhenAvailable = $true
        DontStopOnIdleEnd = $true
        AllowStartIfOnBatteries = $true
        ExecutionTimeLimit = (New-TimeSpan -Hours 2)
    }
    if ($RestartCount -gt 0) {
        $settingsArgs.RestartCount = $RestartCount
        $settingsArgs.RestartInterval = (New-TimeSpan -Minutes 2)
    }
    $settings = New-ScheduledTaskSettingsSet @settingsArgs
    Register-ScheduledTask -TaskName $Name -Action $action -Trigger $Trigger -Settings $settings -Description $Description -Force | Out-Null
    Write-Host "registered: $Name"
}

$syncTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) `
    -RepetitionInterval (New-TimeSpan -Minutes 15) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
Register-MuseStatTask -Name "MuseStat Sync" `
    -Arguments "-m musestat sync --source all" `
    -Trigger $syncTrigger `
    -Description "Import new MusicBee and Navidrome plays into the local MuseStat ledger." `
    -RestartCount 2 `
    -Execute $pythonw

$publishTrigger = New-ScheduledTaskTrigger -Daily -At 23:50
Register-MuseStatTask -Name "MuseStat Publish" `
    -Arguments "-m musestat daily" `
    -Trigger $publishTrigger `
    -Description "Sync both sources, validate the snapshot, commit and push the daily GitHub snapshot." `
    -RestartCount 2 `
    -Execute $pythonw

$dashboardAction = New-ScheduledTaskAction -Execute $pythonw -Argument "-m musestat serve" -WorkingDirectory $Project
$dashboardTrigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(10) `
    -RepetitionInterval (New-TimeSpan -Hours 6) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$dashboardSettings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName "MuseStat Dashboard" -Action $dashboardAction -Trigger $dashboardTrigger `
    -Settings $dashboardSettings -Description "Serve the private MuseStat dashboard on 127.0.0.1:8765." -Force | Out-Null
Write-Host "registered: MuseStat Dashboard"

# Start the dashboard task immediately after sign-in without needing admin
# privileges for an AtLogOn task trigger.
$startup = [Environment]::GetFolderPath("Startup")
$shortcutPath = Join-Path $startup "MuseStat Dashboard.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = "$env:SystemRoot\System32\schtasks.exe"
$shortcut.Arguments = '/run /tn "MuseStat Dashboard"'
$shortcut.WorkingDirectory = $Project
$shortcut.WindowStyle = 7
$shortcut.Description = "Start the MuseStat dashboard at sign-in."
$shortcut.Save()
Write-Host "startup shortcut: $shortcutPath"
Write-Host ""
Get-ScheduledTask -TaskName "MuseStat*" | Select-Object TaskName, State | Format-Table
