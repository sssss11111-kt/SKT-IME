[CmdletBinding()]
param(
  [Parameter(Mandatory)][string]$RimeX64,
  [Parameter(Mandatory)][string]$RimeWin32,
  [Parameter(Mandatory)][string]$RimeData,
  [string]$BoostRoot = $env:BOOST_ROOT,
  [string]$WeaselRoot,
  [string]$MakeNsis = (Join-Path ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)')) 'NSIS\makensis.exe')
)

$ErrorActionPreference = 'Stop'
function Invoke-Checked([string]$Command, [string[]]$Arguments) {
  & $Command @Arguments
  if ($LASTEXITCODE -ne 0) {
    throw "$Command failed with exit code $LASTEXITCODE"
  }
}

$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
if (!$WeaselRoot) { $WeaselRoot = Join-Path $root 'work\weasel' }
$weasel = (Resolve-Path -LiteralPath $WeaselRoot).Path
if (!(Test-Path (Join-Path $weasel 'WeaselTSF\SKTCommitEventHttp.cpp'))) {
  throw 'The SKT-IME Weasel patch is missing. Run scripts/bootstrap-upstream.sh --windows.'
}
if (!$BoostRoot -or !(Test-Path (Join-Path $BoostRoot 'stage\lib'))) {
  throw 'Set -BoostRoot or BOOST_ROOT to a Boost tree with staged Win32 and x64 static libraries.'
}
$env:BOOST_ROOT = (Resolve-Path -LiteralPath $BoostRoot).Path
$programFiles32 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
$vswhere = Join-Path $programFiles32 'Microsoft Visual Studio\Installer\vswhere.exe'
$msbuild = Invoke-Checked $vswhere @('-latest', '-products', '*', '-requires',
  'Microsoft.Component.MSBuild', '-find', 'MSBuild\Current\Bin\amd64\MSBuild.exe') |
  Select-Object -First 1
if (!$msbuild) { throw 'Visual Studio MSBuild was not found.' }

$RimeData = (Resolve-Path -LiteralPath $RimeData).Path
foreach ($required in 'default.yaml', 'luna_pinyin.schema.yaml', 'luna_pinyin.dict.yaml') {
  if (!(Test-Path -LiteralPath (Join-Path $RimeData $required))) {
    throw "Missing Rime package data: $required"
  }
}
$output = Join-Path $weasel 'output'
$rimeX64 = (Resolve-Path -LiteralPath $RimeX64).Path
$rimeWin32 = (Resolve-Path -LiteralPath $RimeWin32).Path
$targets = @(
  @{ Core = $rimeX64; Output = $output; Lib = 'lib64' },
  @{ Core = $rimeWin32; Output = (Join-Path $output 'Win32'); Lib = 'lib' }
)
foreach ($target in $targets) {
  $bin = Join-Path $target.Core 'build\bin\Release'
  $pluginDir = Join-Path $target.Output 'rime-plugins'
  New-Item -ItemType Directory -Force $pluginDir | Out-Null
  Copy-Item -LiteralPath (Join-Path $bin 'rime.dll') -Destination $target.Output -Force
  Copy-Item -LiteralPath (Join-Path $bin 'rime-plugins\librime-skt_ime.dll') -Destination $pluginDir -Force
  Copy-Item -LiteralPath (Join-Path $target.Core 'build\src\Release\rime.lib') -Destination (Join-Path $weasel $target.Lib) -Force
}
$include = Join-Path $weasel 'librime\include'
New-Item -ItemType Directory -Force $include | Out-Null
Copy-Item -Path (Join-Path $rimeX64 'src\rime*.h') -Destination $include -Force
Copy-Item -LiteralPath (Join-Path $weasel 'LICENSE.txt') -Destination $output -Force
Copy-Item -LiteralPath (Join-Path $weasel 'README.md') -Destination (Join-Path $output 'README.txt') -Force
Copy-Item -LiteralPath (Join-Path $weasel 'plum\rime-install.bat') -Destination $output -Force

$data = Join-Path $output 'data'
Copy-Item -Path (Join-Path $RimeData '*') -Destination $data -Recurse -Force
Copy-Item -Path (Join-Path $rimeX64 'dependencies\share\opencc') -Destination $data -Recurse -Force
Copy-Item -LiteralPath (Join-Path $root 'native\skt_ime.schema.yaml') -Destination (Join-Path $data 'luna_pinyin.custom.yaml') -Force
Copy-Item -LiteralPath (Join-Path $root 'native\default.custom.yaml') -Destination (Join-Path $data 'default.custom.yaml') -Force
Copy-Item -LiteralPath (Join-Path $root 'native\weasel.custom.yaml') -Destination (Join-Path $data 'weasel.custom.yaml') -Force
Copy-Item -LiteralPath (Join-Path $root 'native\skt_ime_luna_pinyin.dict.yaml') -Destination $data -Force
# Profile dictionaries still take precedence over this empty shared seed.
Push-Location -LiteralPath $root
try {
  Invoke-Checked python @('-c', 'import sys; from skt_ime.core import CorpusDB; db = CorpusDB(":memory:"); db.export_rime_dict(sys.argv[1]); db.close()',
    (Join-Path $data 'skt_ime_personal.dict.yaml'))
} finally {
  Pop-Location
}

$env:PLATFORM_TOOLSET = 'v143'
foreach ($match in (Select-String -LiteralPath (Join-Path $weasel 'build.bat') -Pattern '^if not defined (VERSION_MAJOR|VERSION_MINOR|VERSION_PATCH) set \1=(\d+)$')) {
  [Environment]::SetEnvironmentVariable($match.Matches[0].Groups[1].Value, $match.Matches[0].Groups[2].Value, 'Process')
}
if (!$env:VERSION_MAJOR -or !$env:VERSION_MINOR -or !$env:VERSION_PATCH) {
  throw 'Could not determine the pinned Weasel version.'
}
$version = "$env:VERSION_MAJOR.$env:VERSION_MINOR.$env:VERSION_PATCH"
$env:PRODUCT_VERSION = "$version.0"
$env:FILE_VERSION = $env:PRODUCT_VERSION

Push-Location -LiteralPath $weasel
try {
  Invoke-Checked cscript.exe @('//Nologo', 'render.js', 'weasel.props', 'BOOST_ROOT', 'PLATFORM_TOOLSET',
    'VERSION_MAJOR', 'VERSION_MINOR', 'VERSION_PATCH', 'PRODUCT_VERSION', 'FILE_VERSION')
  foreach ($architecture in 'x64', 'Win32') {
    Invoke-Checked $msbuild @('weasel.sln', '/p:Configuration=Release', "/p:Platform=$architecture", '/m:4', '/nologo', '/v:minimal')
  }
  Invoke-Checked $MakeNsis @("/DWEASEL_VERSION=$version", '/DWEASEL_BUILD=0',
    "/DPRODUCT_VERSION=$($env:PRODUCT_VERSION)-skt", 'output\install.nsi')
} finally {
  Pop-Location
}
Write-Host "Installer: $(Join-Path $output "archives\weasel-$($env:PRODUCT_VERSION)-skt-installer.exe")"
