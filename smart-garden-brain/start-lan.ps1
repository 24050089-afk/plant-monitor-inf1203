$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $project '.venv-train\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Chưa có môi trường Python .venv-train' }

$addresses = @()
try {
    $addresses = @(Get-NetIPConfiguration -ErrorAction Stop |
        Where-Object { $_.IPv4DefaultGateway -and $_.IPv4Address } |
        ForEach-Object { $_.IPv4Address.IPAddress } | Where-Object {
            $_ -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)'
        } | Select-Object -Unique)
} catch {
    # Some restricted shells cannot query the network cmdlets; ipconfig still works.
    $section = ''
    $sectionIp = ''
    foreach ($line in @(ipconfig.exe)) {
        if ($line -match '^\S.*adapter (.+):\s*$') {
            $section = $Matches[1]
            $sectionIp = ''
        } elseif ($line -match 'IPv4 Address.*:\s*([0-9.]+)') {
            $sectionIp = $Matches[1]
        } elseif ($line -match 'Default Gateway.*:\s*\S+' -and
                $section -notmatch 'WSL|WARP|Virtual|Bluetooth' -and
                $sectionIp -match '^(10\.|192\.168\.|172\.(1[6-9]|2[0-9]|3[01])\.)') {
            $addresses += $sectionIp
        }
    }
    $addresses = @($addresses | Select-Object -Unique)
}
$options = @()
try {
    if (!$addresses.Count) { throw 'Không tìm thấy mạng nội bộ.' }
    $tokenFile = Join-Path $project '.lan-token'
    if (-not (Test-Path -LiteralPath $tokenFile)) {
        $bytes = New-Object byte[] 32
        $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $random.GetBytes($bytes) } finally { $random.Dispose() }
        [System.IO.File]::WriteAllText($tokenFile, [Convert]::ToBase64String($bytes))
    }
    $env:PLANT_LAN_TOKEN = [System.IO.File]::ReadAllText($tokenFile).Trim()
    if ($env:PLANT_LAN_TOKEN.Length -lt 32) { throw 'Mã trong .lan-token quá ngắn' }
    $env:PLANT_VIEWER_HOST = $addresses[0]
    $options = @('--lan')
} catch {
    Write-Warning "Chỉ mở web trên máy tính. $($_.Exception.Message)"
}
try {
    & $python (Join-Path $project 'run.py') --config (Join-Path $project 'config.json') @options
    if ($LASTEXITCODE -ne 0) { throw "Plant Monitor dừng với mã $LASTEXITCODE" }
} finally {
    Remove-Item Env:PLANT_LAN_TOKEN, Env:PLANT_VIEWER_HOST -ErrorAction SilentlyContinue
}
