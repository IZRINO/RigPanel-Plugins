param(
    [Parameter(Mandatory)]
    [ValidateSet('Artifacts', 'Index')]
    [string]$Stage
)
$ErrorActionPreference = 'Stop'

function Invoke-ArchiveGit {
    git -C archive @args
    if ($LASTEXITCODE -ne 0) { throw 'A publication archive Git operation failed.' }
}

function Get-Digest([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

$current = Invoke-ArchiveGit rev-parse --verify HEAD
$sequence = (Get-Content -LiteralPath publication/sequence.txt -Raw).Trim()
if ($sequence -cnotmatch '\A[1-9][0-9]{0,15}\z') { throw 'Invalid publication sequence.' }
$number = ([long]$sequence).ToString('D16')
$relativePaths = @()

if ($Stage -eq 'Artifacts') {
    $base = (Get-Content -LiteralPath publication/archive-base.txt -Raw).Trim()
    if ($current -cne $base) { throw 'The archive advanced. Rebuild from the latest history.' }

    $unsigned = 'publication/candidate/index.json'
    $digest = Get-Digest $unsigned
    $stagedPath = "staged/$digest.json"
    $claimPath = "sequence-claims/$number.txt"
    $claimBytes = "$digest`n"
    if (Test-Path -LiteralPath "archive/$claimPath") {
        if ([IO.File]::ReadAllText((Resolve-Path -LiteralPath "archive/$claimPath")) -cne $claimBytes) {
            throw 'This sequence already belongs to a different candidate.'
        }
    } else {
        New-Item -ItemType Directory -Path archive/sequence-claims -Force | Out-Null
        [IO.File]::WriteAllText((Join-Path (Resolve-Path archive) $claimPath), $claimBytes)
        $relativePaths += $claimPath
    }
    if (Test-Path -LiteralPath "archive/$stagedPath") {
        if ((Get-Digest "archive/$stagedPath") -cne $digest) { throw 'An archived candidate was altered.' }
    } else {
        New-Item -ItemType Directory -Path archive/staged -Force | Out-Null
        Copy-Item -LiteralPath $unsigned -Destination "archive/$stagedPath"
        $relativePaths += $stagedPath
    }
    $message = "Record unsigned candidate for sequence $sequence"
} else {
    $base = $env:STAGED_ARCHIVE
    $history = "history/$number.json"
    if ($current -ceq $base) {
        if (Test-Path -LiteralPath "archive/$history") { throw 'The archive already contains this sequence.' }
        New-Item -ItemType Directory -Path archive/history -Force | Out-Null
        Copy-Item -LiteralPath signed/index.json -Destination "archive/$history"
        $relativePaths += $history
    } else {
        # A failed Pages step can be retried after this same index was archived.
        $parent = Invoke-ArchiveGit rev-parse --verify 'HEAD^'
        $changed = @(Invoke-ArchiveGit diff-tree --no-commit-id --name-only -r HEAD)
        if ($parent -cne $base -or $changed.Count -ne 1 -or $changed[0] -cne $history -or
            (Get-Digest "archive/$history") -cne (Get-Digest signed/index.json)) {
            throw 'The archive advanced with different publication state.'
        }
    }
    $message = "Archive signed index sequence $sequence"
}

if ($relativePaths.Count) {
    Invoke-ArchiveGit add -- @relativePaths
    Invoke-ArchiveGit -c 'user.name=github-actions[bot]' -c 'user.email=41898282+github-actions[bot]@users.noreply.github.com' commit -m $message
    Invoke-ArchiveGit push origin HEAD:refs/heads/publication-archive
    $current = Invoke-ArchiveGit rev-parse --verify HEAD
}
if ($Stage -eq 'Artifacts') { "commit=$current" >> $env:GITHUB_OUTPUT }
