<#
Times every query of the report straight against the model in Power BI Desktop, without the
drawing: 5 runs with an empty cache, then 5 with the cache filled.

Power BI Desktop is brought to the front and has to stay there. Windows slows down programs in
the background, and the same queries then take about twice as long.

The queries come from Performance Analyzer exports, one JSON file per page (see
powerbi/tools/performance.py). Open the report in one Desktop window, then run:

    pwsh powerbi/tools/engine_timings.ps1 -Runs <folder with the exports> -Out <result.json>
#>
param(
    [Parameter(Mandatory)][string]$Runs,
    [Parameter(Mandatory)][string]$Out,
    [int]$Repeat = 5,
    [string]$DesktopBin = 'C:\Program Files\Microsoft Power BI Desktop\bin'
)
$ErrorActionPreference = 'Stop'
Add-Type -Path (Join-Path $DesktopBin 'Microsoft.PowerBI.AdomdClient.dll')

$engines = @(Get-CimInstance Win32_Process -Filter "Name='msmdsrv.exe'")
if ($engines.Count -ne 1) { throw "Open the report in exactly one Desktop window ($($engines.Count) model engines found)." }
$port = (Get-NetTCPConnection -State Listen -OwningProcess $engines[0].ProcessId | Select-Object -First 1).LocalPort
$desktop = $engines[0].ParentProcessId

Add-Type @'
using System; using System.Runtime.InteropServices;
public static class Front {
    [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
    public static uint ProcessId() { uint id; GetWindowThreadProcessId(GetForegroundWindow(), out id); return id; }
}
'@
function Assert-DesktopInFront {
    if ([Front]::ProcessId() -ne $desktop) { throw 'Power BI Desktop is not in front, so the timings would be too slow. Run again.' }
}
[void](New-Object -ComObject WScript.Shell).AppActivate([int]$desktop)
Start-Sleep -Seconds 2
Assert-DesktopInFront

$connection = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection "Data Source=localhost:$port"
$connection.Open()
$database = $connection.Database

function Clear-ModelCache {
    $command = $connection.CreateCommand()
    $command.CommandText = "<ClearCache xmlns=`"http://schemas.microsoft.com/analysisservices/2003/engine`"><Object><DatabaseID>$database</DatabaseID></Object></ClearCache>"
    [void]$command.ExecuteNonQuery()
}

function Measure-Query([string]$text) {
    $command = $connection.CreateCommand()
    $command.CommandText = $text
    $watch = [Diagnostics.Stopwatch]::StartNew()
    $reader = $command.ExecuteReader()
    do { while ($reader.Read()) { } } while ($reader.NextResult())
    $watch.Stop()
    $reader.Close()
    [math]::Round($watch.Elapsed.TotalMilliseconds, 1)
}

$results = foreach ($file in Get-ChildItem $Runs -Filter *.json | Sort-Object Name) {
    $events = (Get-Content $file.FullName -Raw | ConvertFrom-Json).events
    $byId = @{}
    foreach ($e in $events) { $byId[$e.id] = $e }
    $seen = @{}
    foreach ($e in $events | Where-Object name -eq 'Execute DAX Query') {
        # Walk up to the visual that sent the query.
        $node = $e
        while ($node -and $node.name -ne 'Visual Container Lifecycle') { $node = $byId[$node.parentId] }
        $visual = $node.metrics.visualId -replace '-[^-]*$', ''
        if ($seen.ContainsKey($visual)) { continue }
        $seen[$visual] = $true
        $text = $e.metrics.QueryText
        [void](Measure-Query $text)  # the first run of a session also loads columns; not counted
        $cold = 1..$Repeat | ForEach-Object { Clear-ModelCache; Measure-Query $text }
        $warm = 1..$Repeat | ForEach-Object { Measure-Query $text }
        Assert-DesktopInFront
        [ordered]@{ page = $file.BaseName; visual = $visual; cold_ms = @($cold); warm_ms = @($warm) }
    }
}
$connection.Close()
ConvertTo-Json @($results) -Depth 5 | Set-Content $Out -Encoding utf8
"$(@($results).Count) queries timed"
