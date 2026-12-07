$ErrorActionPreference = "Stop"
foreach ($name in @("MuseStat Sync", "MuseStat Publish", "MuseStat Dashboard")) {
    $task = Get-ScheduledTask -TaskName $name -ErrorAction SilentlyContinue
    if ($task) {
        Unregister-ScheduledTask -TaskName $name -Confirm:$false
        Write-Host "removed: $name"
    } else {
        Write-Host "not found: $name"
    }
}

$shortcutPath = Join-Path ([Environment]::GetFolderPath("Startup")) "MuseStat Dashboard.lnk"
if (Test-Path $shortcutPath) {
    Remove-Item $shortcutPath -Force
    Write-Host "removed: $shortcutPath"
}
