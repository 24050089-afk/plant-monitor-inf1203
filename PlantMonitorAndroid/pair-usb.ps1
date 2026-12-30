param([string]$Address)
$ErrorActionPreference='Stop'
$adb=Join-Path $PSScriptRoot '.android-sdk\platform-tools\adb.exe'
$devices=@(& $adb devices | Where-Object {$_ -match '^\S+\s+device\s*$'})
if ($devices.Count -ne 1) { throw 'Connect one authorized phone' }
if (!$Address) {
    $Address = Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.IPv4Address } | ForEach-Object { $_.IPv4Address.IPAddress } | Where-Object { $_ -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)' } | Select-Object -First 1
}
if (!$Address -or $Address -notmatch '^[0-9.]+$') { throw 'Specify -Address with the PC LAN IP' }
$key=[IO.File]::ReadAllText((Join-Path $PSScriptRoot '..\smart-garden-brain\.lan-token')).Trim()
if ($key -notmatch '^[!-~]{32,512}$') { throw 'Invalid viewer key' }
$pkg='vn.plantmonitor.app'
& $adb shell run-as $pkg mkdir -p files
if ($LASTEXITCODE) { throw 'Install the debug APK first' }
"$Address`n$key" | & $adb shell -T "run-as $pkg sh -c 'umask 077; cat > files/pair.tmp && mv files/pair.tmp files/pair'"
if ($LASTEXITCODE) { throw 'USB pairing failed' }
& $adb shell am start -n "$pkg/.MainActivity"
if ($LASTEXITCODE) { throw 'Launch failed' }
