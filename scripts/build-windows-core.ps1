[CmdletBinding()]
param(
  [ValidateSet('x64', 'Win32')]
  [string]$Architecture = 'x64',
  [string]$BoostRoot = $env:BOOST_ROOT,
  [string]$BuildRoot = (Join-Path $env:LOCALAPPDATA "SKT-IME\build-windows-$Architecture")
)

$ErrorActionPreference = 'Stop'

function Invoke-Checked([string]$Command, [string[]]$Arguments) {
  & $Command @Arguments
  if ($LASTEXITCODE -ne 0) {
    throw "$Command failed with exit code $LASTEXITCODE"
  }
}

function Expand-GitTree([string]$Repository, [string]$Revision, [string]$Destination) {
  New-Item -ItemType Directory -Force $Destination | Out-Null
  $archive = Join-Path $BuildRoot ("source-" + [guid]::NewGuid() + ".tar")
  try {
    Invoke-Checked git @('-C', $Repository, 'archive', '--format=tar', "--output=$archive", $Revision)
    Invoke-Checked tar.exe @('-xf', $archive, '-C', $Destination)
  } finally {
    if (Test-Path -LiteralPath $archive) {
      Remove-Item -LiteralPath $archive
    }
  }
}

$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$checkout = Join-Path $root 'work\librime'
if (!(Test-Path (Join-Path $checkout 'CMakeLists.txt'))) {
  throw 'librime checkout is missing. Run scripts/bootstrap-upstream.sh --windows in Git Bash.'
}
if (!$BoostRoot -or !(Test-Path (Join-Path $BoostRoot 'boost\version.hpp'))) {
  throw 'Set -BoostRoot or BOOST_ROOT to a Boost source distribution (1.83 or later).'
}
$BoostRoot = (Resolve-Path -LiteralPath $BoostRoot).Path
$BuildRoot = [IO.Path]::GetFullPath($BuildRoot)
if ($BuildRoot -match '[^\x20-\x7e]') {
  throw 'OpenCC dictionary tools require an ASCII build path. Pass an ASCII directory to -BuildRoot.'
}
New-Item -ItemType Directory -Force $BuildRoot | Out-Null

$revision = Invoke-Checked git @('-C', $checkout, 'rev-parse', 'HEAD')
$patch = Join-Path $root 'platform\patches\librime-windows.patch'
$patchHash = (Get-FileHash -LiteralPath $patch).Hash.Substring(0, 12)
$librime = Join-Path $BuildRoot ("librime-" + $revision.Substring(0, 12) + "-" + $patchHash)
$prepared = Join-Path $librime '.source-prepared'
if (!(Test-Path -LiteralPath $prepared)) {
  Expand-GitTree $checkout $revision $librime
  $dependencies = Invoke-Checked git @('-C', $checkout, 'ls-tree', 'HEAD', 'deps/')
  foreach ($entry in $dependencies) {
    if ($entry -match '^160000 commit (\S+)\s+(deps/\S+)$') {
      $pin = $Matches[1]
      $path = $Matches[2]
      Expand-GitTree (Join-Path $checkout $path) $pin (Join-Path $librime $path)
    }
  }
  Push-Location -LiteralPath $librime
  try {
    Invoke-Checked git @('apply', '--whitespace=error', $patch)
  } finally {
    Pop-Location
  }
  New-Item -ItemType File -Path $prepared | Out-Null
}

$prefix = Join-Path $librime 'dependencies'
$generator = @('-G', 'Visual Studio 17 2022', '-A', $Architecture)
# Some upstream projects declare an older CMake policy and otherwise select /MD.
$runtime = @(
  '-DCMAKE_POLICY_DEFAULT_CMP0091=NEW',
  '-DCMAKE_MSVC_RUNTIME_LIBRARY=MultiThreaded$<$<CONFIG:Debug>:Debug>',
  '-DCMAKE_C_FLAGS_INIT=/utf-8',
  '-DCMAKE_CXX_FLAGS_INIT=/utf-8 /MP4'
)
$dependencyOptions = @(
  @{ Name = 'leveldb'; Options = @('-DLEVELDB_BUILD_TESTS=OFF', '-DLEVELDB_BUILD_BENCHMARKS=OFF') },
  @{ Name = 'yaml-cpp'; Options = @('-DYAML_CPP_BUILD_TESTS=OFF', '-DYAML_CPP_BUILD_TOOLS=OFF', '-DYAML_CPP_BUILD_CONTRIB=OFF') },
  @{ Name = 'googletest'; Options = @('-DBUILD_GMOCK=OFF', '-Dgtest_force_shared_crt=OFF') },
  @{ Name = 'marisa-trie'; Options = @('-DBUILD_TESTING=OFF', '-DENABLE_TOOLS=OFF') },
  @{ Name = 'opencc'; Options = @('-DBUILD_TESTING=OFF') }
)
foreach ($dependency in $dependencyOptions) {
  $source = Join-Path $librime "deps\$($dependency.Name)"
  $build = Join-Path $librime "build-deps\$($dependency.Name)"
  Invoke-Checked cmake (@('-S', $source, '-B', $build, '-DBUILD_SHARED_LIBS=OFF', "-DCMAKE_INSTALL_PREFIX=$prefix") +
    $generator + $runtime + $dependency.Options)
  Invoke-Checked cmake @('--build', $build, '--config', 'Release', '--target', 'install')
}

$librimeBuild = Join-Path $librime 'build'
Invoke-Checked cmake (@('-S', $librime, '-B', $librimeBuild, "-DCMAKE_PREFIX_PATH=$prefix",
  "-DBoost_ROOT=$BoostRoot", "-DBOOST_INCLUDEDIR=$BoostRoot", '-DBUILD_STATIC=ON',
  '-DBUILD_TEST=ON', '-DBUILD_MERGED_PLUGINS=OFF', '-DENABLE_EXTERNAL_PLUGINS=ON') + $generator + $runtime)
Invoke-Checked cmake @('--build', $librimeBuild, '--config', 'Release', '--parallel', '4')
$bin = Join-Path $librimeBuild 'bin\Release'
$oldPath = $env:PATH
try {
  $env:PATH = "$bin;$oldPath"
  Invoke-Checked ctest @('--test-dir', $librimeBuild, '-C', 'Release', '--output-on-failure', '--no-tests=error')
} finally {
  $env:PATH = $oldPath
}

$nativeBuild = Join-Path $librime 'build-skt'
Invoke-Checked cmake (@('-S', (Join-Path $root 'native'), '-B', $nativeBuild,
  "-DLIBRIME_SOURCE_DIR=$librime", "-DLIBRIME_BUILD_DIR=$librimeBuild",
  "-DBOOST_INCLUDE_DIR=$BoostRoot") + $generator + $runtime)
Invoke-Checked cmake @('--build', $nativeBuild, '--config', 'Release')
$plugin = Get-ChildItem -LiteralPath (Join-Path $nativeBuild 'rime-plugins') -Recurse -File -Filter 'librime-skt_ime.dll' |
  Select-Object -First 1
if (!$plugin) {
  throw 'SKT-IME native plugin was not built'
}
$pluginDir = Join-Path $bin 'rime-plugins'
New-Item -ItemType Directory -Force $pluginDir | Out-Null
Copy-Item -LiteralPath $plugin.FullName -Destination (Join-Path $pluginDir $plugin.Name) -Force
$fixture = New-Item -ItemType Directory -Path (Join-Path $librime ("schema-smoke-" + [guid]::NewGuid()))
$sharedData = Join-Path $fixture.FullName 'shared'
$userData = Join-Path $fixture.FullName 'user'
$oldSnapshot = $env:SKT_IME_PREFS_SNAPSHOT
try {
  New-Item -ItemType Directory -Path $sharedData, $userData | Out-Null
  Copy-Item -Path (Join-Path $librime 'data/minimal/*') -Destination $sharedData
  Copy-Item -LiteralPath (Join-Path $prefix 'share/opencc') -Destination $sharedData -Recurse
  Copy-Item -LiteralPath (Join-Path $root 'native/skt_ime.schema.yaml') -Destination (Join-Path $sharedData 'luna_pinyin.custom.yaml')
  Copy-Item -LiteralPath (Join-Path $root 'native/skt_ime_luna_pinyin.dict.yaml') -Destination $sharedData
  @('---', 'name: skt_ime_personal', 'version: "1.0"', 'sort: by_weight',
    'columns: [text, code, weight]', '...', "測試私詞藍鯨`tni hao`t999999") |
    Set-Content -LiteralPath (Join-Path $userData 'skt_ime_personal.dict.yaml') -Encoding utf8
  $env:PATH = "$bin;$oldPath"
  $env:SKT_IME_PREFS_SNAPSHOT = $null
  Invoke-Checked (Join-Path $nativeBuild 'schema-smoke/skt_windows_schema_smoke.exe') @($sharedData, $userData)
} finally {
  $env:PATH = $oldPath
  $env:SKT_IME_PREFS_SNAPSHOT = $oldSnapshot
  $fixturePath = (Resolve-Path -LiteralPath $fixture.FullName).Path
  if ((Split-Path -Parent $fixturePath) -eq $librime -and (Split-Path -Leaf $fixturePath) -like 'schema-smoke-*') {
    Remove-Item -LiteralPath $fixturePath -Recurse -Force
  }
}

Write-Host "librime source/build root: $librime"
Write-Host "librime runtime: $bin"
Write-Host "SKT-IME plugin: $(Join-Path $pluginDir $plugin.Name)"
