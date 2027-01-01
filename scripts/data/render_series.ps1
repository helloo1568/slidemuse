# Local JSON pipe from the Python launcher. Only the bundled renderer runs.
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$renderer = Join-Path $PSScriptRoot 'render_powerpoint.ps1'
[Console]::Out.WriteLine('SlideMuse/1')
while ($null -ne ($line = [Console]::In.ReadLine())) {
    $request = $null
    try {
        $request = ConvertFrom-Json -InputObject $line
        $params = @{
            Deck = [string]$request.deck
            OutputDir = [string]$request.output
            Width = [int]$request.width
            Height = [int]$request.height
            ProcessMarker = [string]$request.marker
            SlideNumbers = [string]$request.slides
            MeasureText = [bool]$request.measure
            FontProof = [string]$request.proof
            RequirePowerPoint = [bool]$request.require_powerpoint
            RequireWps = [bool]$request.require_wps
            SeriesCall = $true
        }
        & $renderer @params | Out-Null
        $reply = @{ id = [int]$request.id; ok = $true }
    } catch {
        $message = $_.Exception.GetType().Name + ' ' + $_.Exception.Message + ' ' + $_.ScriptStackTrace
        $reply = @{ id = [int]$request.id; ok = $false; error = $message }
    }
    [Console]::Out.WriteLine(($reply | ConvertTo-Json -Compress))
}
