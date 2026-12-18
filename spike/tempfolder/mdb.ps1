param([string]$Path, [string]$Dump = "")
# Read a copy of a Jet .mdb read-only: list each table with its row count and its columns
# with their .NET types. With -Dump DIR, write every table to DIR/<table>.tsv, with \N for
# a null cell.
if ([IntPtr]::Size -ne 4) { throw 'Run this in 32-bit Windows PowerShell.' }
$conn = New-Object System.Data.OleDb.OleDbConnection("Provider=Microsoft.Jet.OLEDB.4.0;Data Source=$Path;Mode=Read")
$conn.Open()
$tables = $conn.GetSchema("Tables") | Where-Object { $_.TABLE_TYPE -eq "TABLE" } | ForEach-Object { $_.TABLE_NAME }
foreach ($t in $tables) {
    $cmd = $conn.CreateCommand()
    $cmd.CommandText = "SELECT * FROM [$t]"
    $da = New-Object System.Data.OleDb.OleDbDataAdapter($cmd)
    $dt = New-Object System.Data.DataTable
    [void]$da.Fill($dt)
    $cols = ($dt.Columns | ForEach-Object { "{0}:{1}" -f $_.ColumnName, $_.DataType.Name }) -join ","
    Write-Output ("{0}`t{1} rows`t{2}" -f $t, $dt.Rows.Count, $cols)
    if ($Dump -ne "") {
        $lines = @(($dt.Columns | ForEach-Object { $_.ColumnName }) -join "`t")
        foreach ($r in $dt.Rows) {
            $cells = $r.ItemArray | ForEach-Object {
                if ($_ -is [System.DBNull]) { '\N' }
                else { "$_" -replace "`r", '\r' -replace "`n", '\n' -replace "`t", '\t' }
            }
            $lines += ($cells -join "`t")
        }
        [System.IO.File]::WriteAllLines((Join-Path $Dump "$t.tsv"), $lines, [System.Text.Encoding]::UTF8)
    }
}
$conn.Close()
