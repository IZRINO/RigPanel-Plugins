$ErrorActionPreference = 'Stop'
$index = 'https://izrino.github.io/RigPanel-Plugins/index.json'
$sequence = (Get-Content -LiteralPath publication/sequence.txt -Raw).Trim()
if ($sequence -cnotmatch '\A[1-9][0-9]{0,15}\z' -or
    $env:KEY_ID -cnotmatch '\A[A-Za-z0-9_-]{1,64}\z' -or -not $env:RIGPANEL_OFFICIAL_INDEX_KEYS) {
    throw 'The signing key ID, trust roots or sequence is missing or invalid.'
}
$claimPath = "archive/sequence-claims/$(([long]$sequence).ToString('D16')).txt"
$digest = (Get-FileHash -LiteralPath publication/candidate/index.json -Algorithm SHA256).Hash.ToLowerInvariant()
if ((Get-Content -LiteralPath $claimPath -Raw) -cne "$digest`n") {
    throw 'The candidate differs from the sequence claim.'
}
$history = @()
if (Test-Path -LiteralPath archive/history -PathType Container) {
    $history = @(Get-ChildItem -LiteralPath archive/history -Filter '*.json' -File | Sort-Object Name)
}
if ($history.Count -ne ([long]$sequence - 1)) { throw 'The signed history is incomplete.' }
$historyArgs = @()
if ($sequence -ceq '1') {
    $historyArgs += '--initial-release'
} else {
    foreach ($entry in $history) { $historyArgs += @('--history', $entry.FullName) }
}
New-Item -ItemType Directory -Path signed | Out-Null
$keyPath = Join-Path $env:RUNNER_TEMP 'rigpanel-official-index.pk8'
$keyBytes = $null
try {
    if (-not $env:RIGPANEL_INDEX_SIGNING_KEY_B64) { throw 'The signing environment secret is missing.' }
    try {
        $keyBytes = [Convert]::FromBase64String($env:RIGPANEL_INDEX_SIGNING_KEY_B64)
    } catch {
        throw 'The signing secret is not valid base64.'
    } finally {
        [Environment]::SetEnvironmentVariable('RIGPANEL_INDEX_SIGNING_KEY_B64', $null, 'Process')
    }
    $stream = [IO.File]::Open($keyPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    try { $stream.Write($keyBytes, 0, $keyBytes.Length) } finally { $stream.Dispose() }
    [Array]::Clear($keyBytes, 0, $keyBytes.Length)
    python -B publication/plugin-source.py sign-published publication/candidate `
        --cli ./publication/rigpanel-cli.exe --official --index-url $index --sequence $sequence `
        --key-id $env:KEY_ID --signing-key $keyPath --out signed/index.json @historyArgs
    if ($LASTEXITCODE -ne 0) { throw 'The pinned signing gate failed.' }
} finally {
    if ($keyBytes) { [Array]::Clear($keyBytes, 0, $keyBytes.Length) }
    if (Test-Path -LiteralPath $keyPath) { Remove-Item -LiteralPath $keyPath -ErrorAction Stop }
}
