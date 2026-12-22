# Produce the executable, its single-file ZIP and both checksums from one build.
$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'build.ps1') | Out-Host
& (Join-Path $PSScriptRoot 'tests\check.ps1') | Out-Host
$exe = Get-Item -LiteralPath (Join-Path $PSScriptRoot 'dist\SteamIconFixer.exe')
$version = $exe.VersionInfo.ProductVersion
if ($version -notmatch '^\d+\.\d+\.\d+$') { throw 'Invalid product version' }
$dir = Join-Path $PSScriptRoot "release\v$version"
New-Item -ItemType Directory -Path $dir -Force | Out-Null
$file = Join-Path $dir $exe.Name
Copy-Item -LiteralPath $exe.FullName -Destination $file -Force
$zip = Join-Path $dir 'SteamIconFixer.zip'
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
Add-Type -AssemblyName System.IO.Compression.FileSystem
$level = if ([Enum]::IsDefined([System.IO.Compression.CompressionLevel], 'SmallestSize')) {
    [System.IO.Compression.CompressionLevel]::SmallestSize
} else {
    [System.IO.Compression.CompressionLevel]::Optimal
}
$pack = [System.IO.Compression.ZipFile]::Open($zip, [System.IO.Compression.ZipArchiveMode]::Create)
try { [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($pack, $file, $exe.Name, $level) | Out-Null }
finally { $pack.Dispose() }
$archive = [System.IO.Compression.ZipFile]::OpenRead($zip)
try {
    if ($archive.Entries.Count -ne 1 -or $archive.Entries[0].FullName -ne $exe.Name) {
        throw 'Unexpected ZIP contents'
    }
    $stream = $archive.Entries[0].Open()
    try { $packed = (Get-FileHash -InputStream $stream -Algorithm SHA256).Hash }
    finally { $stream.Dispose() }
} finally { $archive.Dispose() }
if ($packed -ne (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash) {
    throw 'ZIP verification failed'
}
$checksums = foreach ($item in (Get-Item -LiteralPath $file,$zip)) {
    $digest = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    "$digest  $($item.Name)"
}
Set-Content -LiteralPath (Join-Path $dir 'SHA256SUMS.txt') -Value $checksums -Encoding ascii
Get-Item -LiteralPath $file,$zip | Select-Object FullName, Length
