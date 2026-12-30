$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$sdk = Join-Path $project '.android-sdk'
if (-not (Test-Path -LiteralPath (Join-Path $sdk 'platforms\android-35\android.jar'))) {
    throw 'Chưa có Android SDK Platform 35. Chạy setup-android-tools.ps1 trước.'
}
$env:ANDROID_HOME = $sdk
$env:ANDROID_USER_HOME = Join-Path $project '.android-user-home'
$env:GRADLE_USER_HOME = Join-Path $project '.gradle-user-home'
Push-Location $project
try {
    & javac -encoding UTF-8 -d build/properties app/src/main/java/vn/plantmonitor/app/Rules.java app/src/main/java/vn/plantmonitor/app/NoticeRules.java tests/Properties.java
    if ($LASTEXITCODE) { throw 'Property tests failed to compile' }
    & java -cp build/properties vn.plantmonitor.app.Properties
    if ($LASTEXITCODE) { throw 'Property tests failed' }
    & (Join-Path $project 'gradlew.bat') assembleDebug lintDebug --console=plain
    if ($LASTEXITCODE -ne 0) { throw "Build APK thất bại (mã $LASTEXITCODE)" }
} finally {
    Pop-Location
}
$apk = Join-Path $project 'app\build\outputs\apk\debug\app-debug.apk'
if (-not (Test-Path -LiteralPath $apk)) { throw 'Gradle báo thành công nhưng không tìm thấy APK' }
Write-Host "APK: $apk"
