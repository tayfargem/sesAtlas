$ErrorActionPreference = "Stop"

$RepositoryRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$CacheDirectories = Get-ChildItem -LiteralPath $RepositoryRoot -Directory -Filter "__pycache__" -Recurse

foreach ($CacheDirectory in $CacheDirectories) {
    $ResolvedCache = (Resolve-Path -LiteralPath $CacheDirectory.FullName).Path
    if (-not $ResolvedCache.StartsWith($RepositoryRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove a cache outside the repository: $ResolvedCache"
    }
    Remove-Item -LiteralPath $ResolvedCache -Recurse -Force
}

Write-Host "Removed $($CacheDirectories.Count) Python cache directories from $RepositoryRoot"
