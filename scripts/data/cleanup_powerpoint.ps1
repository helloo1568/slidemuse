param([Parameter(Mandatory=$true)][string]$Marker)
$ErrorActionPreference = 'Stop'
$record = Get-Content -LiteralPath $Marker -Raw -Encoding UTF8 | ConvertFrom-Json
if (-not $record.Deck -or -not $record.Owned) { return }
$ownedProcess = Get-Process -Id $record.ProcessId -ErrorAction SilentlyContinue
if (-not $ownedProcess -or $ownedProcess.ProcessName -ne 'POWERPNT' -or
    $ownedProcess.StartTime.ToUniversalTime().Ticks.ToString() -ne $record.StartTicks) { return }
$office = [Runtime.InteropServices.Marshal]::GetActiveObject('PowerPoint.Application')
try {
    # Never terminate a shared Office process. Leave any visible/user-owned document alone.
    foreach ($item in @($office.Presentations)) {
        if ($item.FullName -eq $record.Deck -and $item.ReadOnly -eq -1 -and $item.Windows.Count -eq 0) {
            $item.Close()
            break
        }
    }
}
finally { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($office) }
