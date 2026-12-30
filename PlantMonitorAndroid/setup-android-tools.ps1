param(
    [Parameter(Mandatory = $true)]
    [string]$CommandLineToolsZip
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$archive = (Resolve-Path -LiteralPath $CommandLineToolsZip).Path
$expected = '90ae805d20434428bffcb699c290860f19bb5f66a67e6b330067e3de801fb04a'
$actual = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actual -ne $expected) {
    throw "SHA-256 của ZIP không khớp bản commandlinetools-win-15859902_latest.zip chính thức: $actual"
}

$sdk = Join-Path $project '.android-sdk'
$tools = Join-Path $sdk 'cmdline-tools'
$latest = Join-Path $tools 'latest'
$staging = Join-Path $project '.sdk-staging'
if (-not (Test-Path -LiteralPath $latest)) {
    if (Test-Path -LiteralPath $staging) { throw "Thư mục tạm đã tồn tại: $staging" }
    New-Item -ItemType Directory -Force -Path $tools | Out-Null
    Expand-Archive -LiteralPath $archive -DestinationPath $staging
    $unpacked = Join-Path $staging 'cmdline-tools'
    if (-not (Test-Path -LiteralPath (Join-Path $unpacked 'bin\sdkmanager.bat'))) {
        throw 'ZIP không chứa sdkmanager.bat ở vị trí dự kiến'
    }
    Move-Item -LiteralPath $unpacked -Destination $latest
    $resolvedStage = [System.IO.Path]::GetFullPath($staging)
    $resolvedProject = [System.IO.Path]::GetFullPath($project)
    if (-not $resolvedStage.StartsWith($resolvedProject + [System.IO.Path]::DirectorySeparatorChar, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw 'Đường dẫn dọn tạm không nằm trong dự án'
    }
    Remove-Item -LiteralPath $resolvedStage -Recurse -Force
}

$env:ANDROID_HOME = $sdk
$env:ANDROID_USER_HOME = Join-Path $project '.android-user-home'
New-Item -ItemType Directory -Force -Path $env:ANDROID_USER_HOME | Out-Null
$manager = Join-Path $latest 'bin\sdkmanager.bat'
Write-Host 'Android SDK sẽ hỏi bạn chấp nhận các giấy phép cần thiết.'
& $manager "--sdk_root=$sdk" --licenses
if ($LASTEXITCODE -ne 0) { throw 'Chưa hoàn tất bước giấy phép Android SDK' }
& $manager "--sdk_root=$sdk" 'platform-tools' 'platforms;android-35' 'build-tools;36.0.0'
if ($LASTEXITCODE -ne 0) { throw 'Không cài được các gói Android SDK cần thiết' }
foreach ($required in @('platform-tools\adb.exe', 'platforms\android-35\android.jar', 'build-tools\36.0.0\aapt2.exe')) {
    if (-not (Test-Path -LiteralPath (Join-Path $sdk $required))) {
        throw "Gói SDK chưa được cài: $required. Kiểm tra giấy phép hoặc tải lại gói."
    }
}

$sdkForGradle = $sdk.Replace('\', '/').Replace(':', '\:')
Set-Content -LiteralPath (Join-Path $project 'local.properties') -Value "sdk.dir=$sdkForGradle" -Encoding ascii
Write-Host "Đã chuẩn bị SDK tại $sdk"
Write-Host 'Tiếp theo: .\build-debug.ps1'
