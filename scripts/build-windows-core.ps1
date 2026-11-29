$ErrorActionPreference = "Stop"

$root = Resolve-Path (Join-Path $PSScriptRoot "..")
$librime = Join-Path $root "work\librime"

if (-not (Test-Path (Join-Path $librime "CMakeLists.txt"))) {
  throw "librime checkout is missing"
}

cmake $librime -B (Join-Path $librime "build") `
  -DCMAKE_BUILD_TYPE=Release `
  -DBUILD_MERGED_PLUGINS=OFF `
  -DENABLE_EXTERNAL_PLUGINS=ON
cmake --build (Join-Path $librime "build") --config Release
ctest --test-dir (Join-Path $librime "build") -C Release --output-on-failure

$nativeBuild = Join-Path $root "native\build"
cmake (Join-Path $root "native") -B $nativeBuild `
  -DLIBRIME_SOURCE_DIR="$(Resolve-Path $librime)" `
  -DLIBRIME_BUILD_DIR="$(Join-Path $librime 'build')" `
  -DCMAKE_BUILD_TYPE=Release
cmake --build $nativeBuild --config Release
$plugin = Get-ChildItem (Join-Path $nativeBuild "rime-plugins") -File |
  Where-Object { $_.Name -match '^librime-skt_ime\.(dll|so|dylib)$' } |
  Select-Object -First 1
if (-not $plugin) { throw "SKT-IME native plugin was not built" }
$pluginDir = Join-Path $librime "build\lib\rime-plugins"
New-Item -ItemType Directory -Force $pluginDir | Out-Null
Copy-Item $plugin.FullName (Join-Path $pluginDir $plugin.Name) -Force
