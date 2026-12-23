# Runs a DAX query against the Power BI Desktop model that is currently open (read-only).
# Used only to check that the website gives the same numbers as the Power BI dashboard.
param([Parameter(Mandatory)][string]$QueryFile)
$pbi = Get-Process PBIDesktop -ErrorAction Stop | Select-Object -First 1
$srv = Get-CimInstance Win32_Process -Filter "Name='msmdsrv.exe'" | Select-Object -First 1
$port = (Get-NetTCPConnection -State Listen -OwningProcess $srv.ProcessId | Select-Object -First 1).LocalPort
[void][Reflection.Assembly]::LoadFrom((Join-Path (Split-Path $pbi.Path) 'Microsoft.PowerBI.AdomdClient.dll'))
$c = New-Object Microsoft.AnalysisServices.AdomdClient.AdomdConnection("Data Source=localhost:$port")
$c.Open()
$out = @()
foreach ($q in ((Get-Content $QueryFile -Raw -Encoding UTF8) -split "(?m)^---\s*$")) {
  if (-not $q.Trim()) { continue }
  $cmd = $c.CreateCommand(); $cmd.CommandText = $q
  $r = $cmd.ExecuteReader(); $rows = @()
  while ($r.Read()) { $o = [ordered]@{}; for ($i = 0; $i -lt $r.FieldCount; $i++) { $v = $r.GetValue($i); if ($v -is [DBNull]) { $v = $null } elseif ($v -is [datetime]) { $v = $v.ToString('yyyy-MM-dd') }; $o[$r.GetName($i)] = $v }; $rows += [pscustomobject]$o }
  $r.Close(); $out += ,@($rows)
}
$c.Close()
ConvertTo-Json -InputObject $out -Depth 5 -Compress
