[CmdletBinding()]
param(
    [Parameter(Mandatory)] [uri] $ApiBase,
    [uri] $StudentUrl,
    [switch] $Configure,
    [string] $TelegramProxy,
    [string] $ApiBindAddress
)

$ErrorActionPreference = 'Stop'
if (-not $ApiBase.IsAbsoluteUri -or $ApiBase.Scheme -notin 'http', 'https') {
    throw 'Укажите полный HTTP- или HTTPS-адрес API.'
}
$apiAddress = $ApiBase.AbsoluteUri.TrimEnd('/')
$settingsPath = Join-Path $env:LOCALAPPDATA 'DormFix\telegram-settings.clixml'
if (Test-Path -LiteralPath $settingsPath -PathType Leaf) {
    $settings = Import-Clixml -LiteralPath $settingsPath
} else {
    $settings = [PSCustomObject]@{ ServiceKey = $null; TelegramToken = $null }
}
if (-not $settings.ServiceKey) {
    $settings.ServiceKey = Read-Host 'Вставь TELEGRAM_SERVICE_SECRET с сервера DormFix' -AsSecureString
    if ($settings.ServiceKey.Length -lt 32) { throw 'Ключ API должен содержать минимум 32 символа.' }
}
if ($Configure -or -not $settings.TelegramToken) {
    $candidate = Read-Host 'Вставь токен бота из BotFather' -AsSecureString
    $plain = [Net.NetworkCredential]::new('', $candidate).Password.Trim()
    if ($plain -cnotmatch '^\d{6,15}:[A-Za-z0-9_-]{30,60}$') {
        throw 'Токен имеет неверный формат.'
    }

    try {
        $parameters = @{ Uri = "https://api.telegram.org/bot$plain/getMe"; TimeoutSec = 12 }
        if ($TelegramProxy) { $parameters.Proxy = $TelegramProxy }
        $info = Invoke-RestMethod @parameters
        if (-not $info.ok) { throw 'Telegram rejected the token.' }
    } catch {
        $status = [int]$_.Exception.Response.StatusCode
        if ($status -eq 401 -or $status -eq 404) {
            throw 'Telegram отклонил токен. Проверь актуальный токен в BotFather.'
        }
        throw 'Не удалось проверить токен. Проверь подключение к Telegram и настройки прокси.'
    }

    $settings.TelegramToken = ConvertTo-SecureString $plain -AsPlainText -Force
    "Подключен @$($info.result.username)"
}
$settingsDirectory = Split-Path -Parent $settingsPath
New-Item -ItemType Directory -Path $settingsDirectory -Force | Out-Null
$settings | Export-Clixml -LiteralPath $settingsPath

$env:DORMFIX_TELEGRAM_TOKEN = [Net.NetworkCredential]::new('', $settings.TelegramToken).Password
$env:TELEGRAM_SERVICE_SECRET = [Net.NetworkCredential]::new('', $settings.ServiceKey).Password
$env:DORMFIX_API_BASE = $apiAddress
$env:DORMFIX_STUDENT_URL = if ($StudentUrl) { $StudentUrl.AbsoluteUri } else { "$apiAddress/student/" }
$env:DORMFIX_TELEGRAM_PROXY = $TelegramProxy
$env:DORMFIX_API_BIND_ADDRESS = $ApiBindAddress
$python = Join-Path (Split-Path -Parent $PSScriptRoot) '.venv\Scripts\python.exe'
try {
    & $python -X utf8 -B -u (Join-Path $PSScriptRoot 'run.py')
    if ($LASTEXITCODE -ne 0) { throw 'Бот остановился. Проверь сообщение выше.' }
} finally {
    foreach ($variable in 'DORMFIX_TELEGRAM_TOKEN','TELEGRAM_SERVICE_SECRET','DORMFIX_API_BASE','DORMFIX_STUDENT_URL','DORMFIX_TELEGRAM_PROXY','DORMFIX_API_BIND_ADDRESS') {
        Remove-Item -LiteralPath "Env:$variable" -ErrorAction SilentlyContinue
    }
}
