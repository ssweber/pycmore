param([string]$Path, [string]$Sql = "", [string]$SqlFile = "")
# Run SQL on a Jet .mdb and print the number of rows that each statement changed.
# -Sql runs one statement. -SqlFile runs each non-empty line of a UTF-8 file that does not
# start with "--". All statements run in one transaction.
if ([IntPtr]::Size -ne 4) { throw 'Run this in 32-bit Windows PowerShell.' }
$statements = @()
if ($Sql -ne "") { $statements += $Sql }
if ($SqlFile -ne "") {
    $statements += [System.IO.File]::ReadAllLines($SqlFile, [System.Text.Encoding]::UTF8) |
        Where-Object { $_.Trim() -ne "" -and -not $_.StartsWith("--") }
}
$conn = New-Object System.Data.OleDb.OleDbConnection("Provider=Microsoft.Jet.OLEDB.4.0;Data Source=$Path")
$conn.Open()
$tx = $conn.BeginTransaction()
try {
    foreach ($s in $statements) {
        $cmd = $conn.CreateCommand()
        $cmd.Transaction = $tx
        $cmd.CommandText = $s
        Write-Output ("{0} <- {1}" -f $cmd.ExecuteNonQuery(), $s)
    }
    $tx.Commit()
} catch {
    $tx.Rollback()
    throw
} finally {
    $conn.Close()
}
