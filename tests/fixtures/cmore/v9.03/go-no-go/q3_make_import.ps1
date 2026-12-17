# Build the Q3 Language Edit import file from the fixture's Language Edit export.
#
# Run with 32-bit Windows PowerShell, because the Jet 4.0 OLE DB provider is 32-bit only:
#   C:\Windows\SysWOW64\WindowsPowerShell\v1.0\powershell.exe -NoProfile -File q3_make_import.ps1 EXPORT.XLS OUT.xls
#
# The script copies the export and changes three texts through Jet, the driver C-more uses:
# - Language1 of Screen 1 / PB_Pump / OnText: "Pump On" -> "Pump On (L1 import)"
# - Language1 of <Message> 8: "Tank level low, check valve" -> "Tank low (L1 import)"
# - Language2 of Screen 1 / PB_Fan / OnText: "On" -> "Läuft (L2 import)"
param([Parameter(Mandatory)] [string] $Export, [Parameter(Mandatory)] [string] $Out)

$ErrorActionPreference = 'Stop'
Copy-Item -LiteralPath $Export -Destination $Out -Force
$conn = New-Object System.Data.OleDb.OleDbConnection(
    "Provider=Microsoft.Jet.OLEDB.4.0;Data Source=$Out;Extended Properties='Excel 8.0;HDR=YES;IMEX=0'")
$conn.Open()
$changes = @(
    @('Language1', 'Pump On (L1 import)', 'Screen 1', 'PB_Pump', 'OnText'),
    @('Language1', 'Tank low (L1 import)', '<Message>', '8', 'Text'),
    @('Language2', "L$([char]0xE4)uft (L2 import)", 'Screen 1', 'PB_Fan', 'OnText')
)
foreach ($c in $changes) {
    $cmd = $conn.CreateCommand()
    $cmd.CommandText = "UPDATE [Lang`$] SET [$($c[0])] = ? WHERE [Key1] = ? AND [Key2] = ? AND [Key3] = ?"
    foreach ($v in $c[1..4]) { [void]$cmd.Parameters.AddWithValue('?', $v) }
    $n = $cmd.ExecuteNonQuery()
    if ($n -ne 1) { throw "expected 1 row for $($c -join ' / '), got $n" }
    Write-Output "updated $($c[2]) / $($c[3]) / $($c[4]) $($c[0])"
}
$conn.Close()
