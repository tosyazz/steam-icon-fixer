$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $compiler)) {
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
}
$files = (Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'src') -Filter '*.cs').FullName
$dist = Join-Path $PSScriptRoot 'dist'
New-Item -ItemType Directory -Path $dist -Force | Out-Null
$exe = Join-Path $dist 'SteamIconFixer.exe'
$license = Join-Path $PSScriptRoot 'LICENSE'
$manifest = Join-Path $PSScriptRoot 'src\app.manifest'
& $compiler /nologo /target:winexe /platform:anycpu /optimize+ /debug- /codepage:65001 /r:System.Web.Extensions.dll "/win32manifest:$manifest" "/resource:$license,LICENSE" "/out:$exe" $files
if ($LASTEXITCODE) { throw 'Compile failed' }
Get-Item -LiteralPath $exe | Select-Object FullName, Length
