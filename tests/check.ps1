param([switch]$Live)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler)) {
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
$files = (Get-ChildItem -LiteralPath (Join-Path $root 'src') -Filter '*.cs').FullName
$run = Join-Path $root 'build\qa'
New-Item -ItemType Directory -Path $run -Force | Out-Null
$exe = Join-Path $run 'check.exe'
& $compiler /nologo /codepage:65001 /target:exe /optimize+ /main:SteamIcons.CoreTests "/out:$exe" /r:System.Web.Extensions.dll $files (Join-Path $PSScriptRoot 'CoreTests.cs')
if ($LASTEXITCODE) { throw 'Test compilation failed' }
Push-Location -LiteralPath $run
try {
    $temp = Join-Path (Join-Path $root 'build') ('sample-' + [Guid]::NewGuid().ToString('N'))
    if ($Live) { & $exe $temp live } else { & $exe $temp }
    if ($LASTEXITCODE) { throw 'Test failed' }
} finally {
    Pop-Location
}
