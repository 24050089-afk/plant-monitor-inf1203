$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$adb = Join-Path $project '.android-sdk\platform-tools\adb.exe'
$apk = Join-Path $project 'app\build\outputs\apk\debug\app-debug.apk'
if (-not (Test-Path -LiteralPath $adb)) { throw 'Chưa có ADB. Chạy setup-android-tools.ps1 trước.' }
if (-not (Test-Path -LiteralPath $apk)) { throw 'Chưa có APK. Chạy build-debug.ps1 trước.' }
$lines = @(& $adb devices)
if ($LASTEXITCODE -ne 0) { throw 'ADB không chạy được' }
$ready = @($lines | Where-Object { $_ -match '^\S+\s+device\s*$' })
if ($ready.Count -ne 1) {
    $lines | Write-Host
    throw 'Cần đúng một điện thoại ở trạng thái device. Kiểm tra cáp USB và lời nhắc cấp quyền trên điện thoại.'
}
& $adb install -r $apk
if ($LASTEXITCODE -ne 0) { throw 'Cài APK qua ADB thất bại' }
& $adb shell am start -n 'vn.plantmonitor.app/.MainActivity'
if ($LASTEXITCODE -ne 0) { throw 'Không mở được ứng dụng sau khi cài' }
Write-Host 'Đã cài và mở Plant Monitor trên điện thoại.'
