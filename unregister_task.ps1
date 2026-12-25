param(
    [string]$TaskName = "FinalZeroDaily"
)
Write-Host "Deleting scheduled task: $TaskName"
Start-Process -FilePath schtasks -ArgumentList '/Delete','/TN',$TaskName,'/F' -NoNewWindow -Wait
Write-Host "Done."
