# pycmore's Jet worker. It runs in 32-bit Windows PowerShell, which has the Jet 4.0 OLE DB
# provider that C-more's EA_.mdb needs. It reads one JSON request from stdin, opens the
# database, runs the request, closes the database and writes one JSON response to stdout.
#
# Requests:
#   {"op": "hello"}
#   {"op": "tables", "path": P}
#   {"op": "query", "path": P, "sql": [S, ...]}  (each S is a SELECT, read in one connection)
#   {"op": "write", "path": P, "guards": [{"sql": S, "hash": H}, ...],
#    "statements": [{"sql": S, "params": [[TYPE, VALUE], ...], "expect": N}, ...]}
# The VALUE of a Double is the 64 bits of the number as a signed integer. ConvertFrom-Json reads
# a number with a fraction as a decimal, and the conversion to a double can change the last bit.
# Each query result carries "hash", the SHA-256 of the result's JSON. A write first runs each
# guard SELECT inside its transaction and compares the hash. Then it runs every statement.
# If a guard's hash differs, a statement changes a number of rows other than its "expect",
# or any statement fails, the worker rolls the transaction back. An error response then has
# "nothing_written": true. A guard that differs also gives "code": "guard".
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$utf8 = New-Object System.Text.UTF8Encoding($false)
[Console]::InputEncoding = $utf8
[Console]::OutputEncoding = $utf8
Add-Type -AssemblyName System.Data

function ConvertTo-Cell($value) {
    if ($value -is [System.DBNull] -or $null -eq $value) { return $null }
    if ($value -is [DateTime]) { return $value.ToString('o') }
    if ($value -is [byte[]]) { return @{ bytes = [Convert]::ToBase64String($value) } }
    if ($value -is [decimal]) { return [double]$value }
    return $value
}

function Open-Database([string]$Path, [bool]$ReadOnly) {
    $builder = New-Object System.Data.OleDb.OleDbConnectionStringBuilder
    $builder['Provider'] = 'Microsoft.Jet.OLEDB.4.0'
    $builder['Data Source'] = $Path
    if ($ReadOnly) { $builder['Mode'] = 'Read' } else { $builder['Mode'] = 'Share Deny None' }
    $builder['OLE DB Services'] = -2
    $connection = New-Object System.Data.OleDb.OleDbConnection($builder.ConnectionString)
    $connection.Open()
    return $connection
}

function Get-Hash($Result) {
    $json = ConvertTo-Json -InputObject $Result -Depth 10 -Compress
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $bytes = $sha.ComputeHash($utf8.GetBytes($json))
        return -join ($bytes | ForEach-Object { $_.ToString('x2') })
    } finally {
        $sha.Dispose()
    }
}

function Invoke-Query($Connection, [string]$Sql, $Transaction = $null) {
    $command = $Connection.CreateCommand()
    if ($null -ne $Transaction) { $command.Transaction = $Transaction }
    $command.CommandText = $Sql
    $reader = $command.ExecuteReader()
    try {
        $columns = New-Object 'System.Collections.Generic.List[object]'
        for ($i = 0; $i -lt $reader.FieldCount; $i++) {
            $columns.Add(@{ name = $reader.GetName($i); type = $reader.GetFieldType($i).Name })
        }
        $rows = New-Object 'System.Collections.Generic.List[object]'
        while ($reader.Read()) {
            $row = New-Object object[] $reader.FieldCount
            for ($i = 0; $i -lt $reader.FieldCount; $i++) { $row[$i] = ConvertTo-Cell $reader.GetValue($i) }
            $rows.Add($row)
        }
        $result = [ordered]@{ columns = $columns.ToArray(); rows = $rows.ToArray() }
        $result['hash'] = Get-Hash $result
        return $result
    } finally {
        $reader.Dispose()
        $command.Dispose()
    }
}

$response = $null
$connection = $null
# Only a write can change the database. Every other request writes nothing, also on error.
$nothingWritten = $true
$errorCode = $null
try {
    $request = ConvertFrom-Json -InputObject ([Console]::In.ReadToEnd())
    if ($request.op -eq 'hello') {
        if ([IntPtr]::Size -ne 4) { throw 'The Jet worker needs 32-bit Windows PowerShell.' }
        if ($null -eq [Type]::GetTypeFromProgID('Microsoft.Jet.OLEDB.4.0')) {
            throw 'The Microsoft Jet OLE DB 4.0 provider is not registered.'
        }
        $result = @{ bits = 32; version = 1 }
    } elseif ($request.op -eq 'tables') {
        $connection = Open-Database $request.path $true
        $names = $connection.GetSchema('Tables') | Where-Object { $_.TABLE_TYPE -eq 'TABLE' } |
            ForEach-Object { [string]$_.TABLE_NAME }
        $result = @{ tables = @($names) }
    } elseif ($request.op -eq 'query') {
        $connection = Open-Database $request.path $true
        $results = New-Object 'System.Collections.Generic.List[object]'
        foreach ($sql in @($request.sql)) { $results.Add((Invoke-Query $connection $sql)) }
        $result = @{ results = $results.ToArray() }
    } elseif ($request.op -eq 'write') {
        # Until Commit is called, an error leaves the database as it was.
        $nothingWritten = $true
        $connection = Open-Database $request.path $false
        $transaction = $connection.BeginTransaction()
        $counts = New-Object 'System.Collections.Generic.List[int]'
        try {
            foreach ($guard in @($request.guards)) {
                if ($null -eq $guard) { continue }
                $read = Invoke-Query $connection $guard.sql $transaction
                if ($read['hash'] -ne $guard.hash) {
                    $errorCode = 'guard'
                    throw ('The database changed since pycmore read it: ' + $guard.sql)
                }
            }
            foreach ($statement in $request.statements) {
                $command = $connection.CreateCommand()
                $command.Transaction = $transaction
                $command.CommandText = $statement.sql
                foreach ($param in @($statement.params)) {
                    if ($null -eq $param) { continue }
                    $parameter = $command.CreateParameter()
                    $parameter.OleDbType = [System.Data.OleDb.OleDbType]$param[0]
                    if ($null -eq $param[1]) { $parameter.Value = [DBNull]::Value }
                    elseif ($param[0] -eq 'Double') {
                        $parameter.Value = [BitConverter]::Int64BitsToDouble([long]$param[1])
                    }
                    else { $parameter.Value = $param[1] }
                    [void]$command.Parameters.Add($parameter)
                }
                $count = $command.ExecuteNonQuery()
                $command.Dispose()
                if ($null -ne $statement.expect -and $count -ne [int]$statement.expect) {
                    throw ("The statement changed $count rows, not $($statement.expect): " + $statement.sql)
                }
                $counts.Add($count)
            }
            $nothingWritten = $false
            $transaction.Commit()
        } catch {
            if ($nothingWritten) {
                try { $transaction.Rollback() } catch {
                    $nothingWritten = $false
                    [Console]::Error.WriteLine('Rollback failed: ' + $_.Exception.Message)
                }
            }
            throw
        }
        $result = @{ counts = $counts.ToArray() }
    } else {
        throw "Unknown request: $($request.op)"
    }
    $response = @{ ok = $true; result = $result }
} catch {
    $exception = $_.Exception
    while ($null -ne $exception.InnerException) { $exception = $exception.InnerException }
    $response = @{ ok = $false; error = $exception.Message; nothing_written = $nothingWritten }
    if ($null -ne $errorCode) { $response['code'] = $errorCode }
} finally {
    if ($null -ne $connection) { $connection.Dispose() }
}
# Escape every character outside ASCII, so that the console's code page cannot change it.
$json = ConvertTo-Json -InputObject $response -Depth 10 -Compress
$json = [regex]::Replace($json, '[^\x00-\x7F]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
[Console]::Out.Write($json)
[Console]::Out.Flush()
