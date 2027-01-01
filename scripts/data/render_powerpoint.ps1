param(
    [Parameter(Mandatory = $true)][string]$Deck,
    [Parameter(Mandatory = $true)][string]$OutputDir,
    [Parameter(Mandatory = $true)][int]$Width,
    [Parameter(Mandatory = $true)][int]$Height,
    [string]$SlideNumbers = '',
    [string]$ProcessMarker = '',
    [string]$FontProof = '',
    [switch]$RequirePowerPoint,
    [switch]$RequireWps,
    [switch]$SeriesCall,
    [switch]$MeasureText
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$gate = [Threading.Mutex]::new($false, 'Local\SlideMuseProPowerPointRender')
$acquired = $false
$app = $null
$presentation = $null
$owned = $false
$existing = @()
function Measure-Frame($shape, $page, $cell, $frame, $unsupported) {
    $identity = @{page_number=[int]$page; element_id=($shape.Name -split ' \| ',2)[0]}
    if ($cell) { $identity.cell = $cell }
    if ($unsupported -or $shape.Rotation -ne 0) {
        return ($identity + @{status='unverified'; reason='Rotated/grouped text requires visual review'})
    }
    if (-not $frame.HasText) { return $null }
    $range = $frame.TextRange
    return ($identity + @{status='measured';
        content_width_pt=[double]$range.BoundWidth; content_height_pt=[double]$range.BoundHeight;
        available_width_pt=[double]($shape.Width-$frame.MarginLeft-$frame.MarginRight);
        available_height_pt=[double]($shape.Height-$frame.MarginTop-$frame.MarginBottom);
        bounds=@([double]$range.BoundLeft,[double]$range.BoundTop,[double]$range.BoundWidth,[double]$range.BoundHeight)})
}
function Measure-Shapes($shapes, $page, $unsupported=$false) {
    $records = @()
    foreach ($shape in $shapes) {
        if ($shape.Type -eq 6) { $records += @(Measure-Shapes $shape.GroupItems $page $true); continue }
        if ($shape.HasTable) {
            for ($row=1; $row -le $shape.Table.Rows.Count; $row++) {
                for ($col=1; $col -le $shape.Table.Columns.Count; $col++) {
                    $cellShape = $shape.Table.Cell($row,$col).Shape
                    $item = Measure-Frame $cellShape $page @($row,$col) $cellShape.TextFrame2 $unsupported
                    if ($item) { $item.element_id=($shape.Name -split ' \| ',2)[0]; $records += $item }
                }
            }
            $records += @{page_number=[int]$page; element_id=($shape.Name -split ' \| ',2)[0];
                status='table_bounds'; bounds=@([double]$shape.Left,[double]$shape.Top,[double]$shape.Width,[double]$shape.Height)}
        } elseif ($shape.HasTextFrame) {
            $item = Measure-Frame $shape $page $null $shape.TextFrame2 $unsupported
            if ($item) { $records += $item }
        }
    }
    return $records
}
try {
    try { $acquired = $gate.WaitOne([TimeSpan]::FromSeconds(100)) }
    catch [Threading.AbandonedMutexException] { $acquired = $true }
    if (-not $acquired) { throw 'PowerPoint busy. Another Slidemuse PPT task is still rendering.' }
    $existing = @(Get-Process POWERPNT -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
    # A second suite may own the new-object handler while PowerPoint is running.
    # Calibrate with the actual PowerPoint text engine in that case.
    if ($RequireWps -and ($RequirePowerPoint -or $FontProof)) { throw 'Incompatible render options' }
    if (-not ('SlideMuseRot' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
public static class SlideMuseRot {
    [DllImport("ole32.dll")] static extern int GetRunningObjectTable(int reserved, out IRunningObjectTable rot);
    [DllImport("ole32.dll")] static extern int CreateBindCtx(int reserved, out IBindCtx ctx);
    public static object[] Documents() {
        var result = new System.Collections.Generic.List<object>();
        IRunningObjectTable rot; IBindCtx ctx;
        if (GetRunningObjectTable(0, out rot) != 0 || CreateBindCtx(0, out ctx) != 0) return result.ToArray();
        IEnumMoniker names;
        rot.EnumRunning(out names);
        var m = new IMoniker[1];
        while (names.Next(1, m, IntPtr.Zero) == 0) {
            try {
                string s; m[0].GetDisplayName(ctx, null, out s);
                if (!s.EndsWith(".pptx", StringComparison.OrdinalIgnoreCase)) continue;
                object doc;
                if (rot.GetObject(m[0], out doc) == 0 && doc != null) result.Add(doc);
            } catch (COMException) { }
            finally { Marshal.ReleaseComObject(m[0]); }
        }
        Marshal.ReleaseComObject(names);
        Marshal.ReleaseComObject(ctx);
        Marshal.ReleaseComObject(rot);
        return result.ToArray();
    }
}
'@
    }
    function Find-HostApp([bool]$wps) {
        foreach ($doc in [SlideMuseRot]::Documents()) {
            try {
                $candidate = $doc.Application
                if (($wps -and $candidate.Path -match 'WPS Office|Kingsoft|office6') -or
                    (-not $wps -and $candidate.Path -match 'Microsoft Office')) { return $candidate }
            } catch { }
        }
    }
    if ($RequireWps) {
        $app = Find-HostApp $true
        if ($null -eq $app) {
            try { $app = [Runtime.InteropServices.Marshal]::GetActiveObject('kwpp.Application') } catch { }
        }
        if ($null -eq $app) {
            $wpsKey = [Microsoft.Win32.Registry]::GetValue('HKEY_CLASSES_ROOT\kwpp.Application\CLSID', '', '')
            if (-not $wpsKey) { throw 'WPS Presentation is not registered' }
            $server = [Microsoft.Win32.Registry]::GetValue("HKEY_CLASSES_ROOT\CLSID\$wpsKey\LocalServer32", '', '')
            if ($server -match '(?i)^\s*"?([^"]*?\\(?:wps|wpp)\.exe)') {
                $wpsBinary = Join-Path ([IO.Path]::GetDirectoryName($Matches[1])) 'wpp.exe'
            }
            if ($existing.Count -eq 0 -or @(Get-Process wpp -ErrorAction SilentlyContinue).Count) {
                try { $app = New-Object -ComObject kwpp.Application } catch { }
            }
        }
        if (($null -eq $app -or $app.Path -notmatch 'WPS Office|Kingsoft|office6') -and
            $wpsBinary -match '(?i)\\office6\\wpp\.exe$' -and (Test-Path -LiteralPath $wpsBinary -PathType Leaf) -and
            $Deck -match '\.pptx$') {
            $app = $null
            $helper = Start-Process -FilePath $wpsBinary -ArgumentList ('"'+$Deck+'"') -WindowStyle Hidden -PassThru
            for ($n = 0; $n -lt 70 -and $null -eq $app; $n++) {
                foreach ($doc in [SlideMuseRot]::Documents()) {
                    try {
                        if ($doc.FullName -eq $Deck -and $doc.Application.Path -match 'WPS Office|Kingsoft|office6') {
                            $presentation = $doc
                            $app = $doc.Application
                            break
                        }
                    } catch { }
                }
                if ($null -eq $app) {
                    try {
                        $active = [Runtime.InteropServices.Marshal]::GetActiveObject('kwpp.Application')
                        if ($active.Path -match 'WPS Office|Kingsoft|office6') {
                            foreach ($p in $active.Presentations) {
                                if ($p.FullName -eq $Deck) { $presentation = $p; $app = $active; break }
                            }
                        }
                    } catch { }
                }
                if ($null -eq $app) { Start-Sleep -Milliseconds 200 }
            }
        }
        if ($null -eq $app -or $app.Path -notmatch 'WPS Office|Kingsoft|office6') { throw 'WPS Presentation unavailable' }
    }
    if (-not $RequireWps -and $existing.Count -gt 0) {
        $app = Find-HostApp $false
        try {
            $active = [Runtime.InteropServices.Marshal]::GetActiveObject('PowerPoint.Application')
            if ($active.Path -match 'Microsoft Office') { $app = $active }
        } catch [Runtime.InteropServices.COMException] { }
    }
    # A second office suite can own the COM class even with Microsoft Office
    # installed. Use only the local machine's registered Office executable.
    $started = $null
    if (($FontProof -or $RequirePowerPoint) -and $null -eq $app) {
        $server = [Microsoft.Win32.Registry]::GetValue('HKEY_CLASSES_ROOT\CLSID\{91493441-5A91-11CF-8700-00AA0060263B}\LocalServer32', '', '')
        if ($server -match 'WPS Office|Kingsoft|office6|wpp\.exe') {
            $office = [Microsoft.Win32.Registry]::GetValue('HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\POWERPNT.EXE', '', '')
            if ($office -notmatch '\\Microsoft Office\\.+\\POWERPNT\.EXE$' -or -not (Test-Path -LiteralPath $office -PathType Leaf)) {
                throw 'Microsoft PowerPoint is required for this render. Only WPS is registered.'
            }
            if ($existing.Count -eq 0) {
                $started = Start-Process -FilePath $office -ArgumentList '/Automation' -WindowStyle Hidden -PassThru
            }
            for ($tryIndex = 0; $tryIndex -lt 25; $tryIndex++) {
                try {
                    $active = [Runtime.InteropServices.Marshal]::GetActiveObject('PowerPoint.Application')
                    if ($active.Path -match 'Microsoft Office') { $app = $active; break }
                    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($active)
                } catch [Runtime.InteropServices.COMException] { }
                Start-Sleep -Milliseconds 200
            }
            if ($null -eq $app -and $Deck -match '\.pptx$') {
                # An existing WPS instance can shadow the application moniker. Bind the working file instead.
                $helper = Start-Process -FilePath $office -ArgumentList ('"'+$Deck+'"') -WindowStyle Hidden -PassThru
                for ($n = 0; $n -lt 65 -and $null -eq $app; $n++) {
                    foreach ($doc in [SlideMuseRot]::Documents()) {
                        try {
                            if ($doc.FullName -eq $Deck -and $doc.Application.Path -match 'Microsoft Office') {
                                $presentation = $doc
                                $app = $doc.Application
                                break
                            }
                        } catch { }
                    }
                    if ($null -eq $app) { Start-Sleep -Milliseconds 200 }
                }
            }
            if ($null -eq $app) { throw 'Microsoft PowerPoint did not become available for this render.' }
        }
    }
    if ($null -eq $app) { $app = New-Object -ComObject PowerPoint.Application }
    # COM may return an existing interactive instance. Never quit or kill it.
    if (-not ('SlideMuseWindow' -as [type])) {
        Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class SlideMuseWindow { [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out uint pid); }'
    }
    [uint32]$applicationProcessId = 0
    $hostName = if ($app.Path -match 'WPS Office|Kingsoft|office6') { 'wps' } else { 'powerpoint' }
    if ($app.Path -notmatch 'WPS Office|Kingsoft|office6|Microsoft Office') { throw 'Unknown presentation host' }
    if ($RequirePowerPoint -and $hostName -ne 'powerpoint') { throw 'Microsoft PowerPoint unavailable' }
    $ticks = ''
    if ($app.HWND) {
        [void][SlideMuseWindow]::GetWindowThreadProcessId([IntPtr]$app.HWND,[ref]$applicationProcessId)
    }
    if ($applicationProcessId) {
        $applicationProcess = Get-Process -Id $applicationProcessId -ErrorAction SilentlyContinue
        if ($applicationProcess -and $applicationProcess.StartTime) {
            $ticks = $applicationProcess.StartTime.ToUniversalTime().Ticks.ToString()
            $owned = $applicationProcess.ProcessName -eq 'POWERPNT' -and $existing -notcontains $applicationProcessId
            if ($started) { $owned = $owned -and $started.Id -eq $applicationProcessId }
        }
    }
    if ($ProcessMarker) {
        @{Deck=$Deck; Owned=$owned; ProcessId=[int]$applicationProcessId; StartTicks=$ticks; Renderer=$hostName} |
            ConvertTo-Json | Set-Content -LiteralPath $ProcessMarker -Encoding UTF8
    }
    $opened = $presentation
    if ($null -eq $opened) { $opened = $app.Presentations.Open($Deck, $true, $false, $false) }
    if ([IO.Path]::GetFullPath($opened.FullName) -ne [IO.Path]::GetFullPath($Deck)) {
        throw 'Renderer did not open the designated working copy'
    }
    $presentation = $opened
    if ($presentation.Application.Path -ne $app.Path) { throw 'Document host mismatch' }
    $selected = if ($SlideNumbers) { @($SlideNumbers.Split(',') | ForEach-Object { [int]$_ }) } else { @(1..$presentation.Slides.Count) }
    if (($selected | Select-Object -Unique).Count -ne $selected.Count) { throw 'Duplicate slide indices' }
    if ($FontProof) {
        if ($hostName -ne 'powerpoint') { throw 'Use Microsoft PowerPoint to verify embedded lettering' }
        $presentation.SaveCopyAs($FontProof, 32)
    }
    foreach ($index in $selected) {
        if ($index -lt 1 -or $index -gt $presentation.Slides.Count) { throw 'Slide index outside deck' }
        $target = Join-Path $OutputDir ('{0:D3}.png' -f $index)
        if (-not $FontProof) {
            $presentation.Slides.Item($index).Export($target, 'PNG', $Width, $Height)
        }
        if ($MeasureText) {
            $records = @(Measure-Shapes $presentation.Slides.Item($index).Shapes $index)
            $measurement = @{version='1.0'; page_number=[int]$index; items=$records;
                slide_width_pt=[double]$presentation.PageSetup.SlideWidth; slide_height_pt=[double]$presentation.PageSetup.SlideHeight}
            $measurement | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $OutputDir ('{0:D3}.layout.json' -f $index)) -Encoding UTF8
        }
    }
}
catch {
    if ($SeriesCall) { throw }
    [Console]::Error.WriteLine(($_.Exception.GetType().Name + ' ' + $_.Exception.Message + ' ' + $_.ScriptStackTrace))
    exit 1
}
finally {
    try {
        if ($null -ne $presentation) {
            $presentation.Close()
            [void][Runtime.InteropServices.Marshal]::ReleaseComObject($presentation)
        }
        if ($null -ne $app) {
            if ($owned -and $app.Presentations.Count -eq 0) { $app.Quit() }
            [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
        }
    }
    finally {
        if ($acquired) { $gate.ReleaseMutex() }
        $gate.Dispose()
    }
}
