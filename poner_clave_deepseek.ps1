# Guarda tu clave de DeepSeek como secreto del repositorio diario-semilla en GitHub
# y lanza la edicion del dia. La clave no se muestra ni se guarda en este PC.
$ErrorActionPreference = "Continue"   # los avisos de gh por stderr no deben cortar el script
trap { Write-Host ""; Write-Host "ERROR: $_" -ForegroundColor Red; Read-Host "Pulsa Enter para cerrar"; exit 1 }
$repo = "salesangel2009-beep/diario-semilla"

function Find-Gh {
    $c = Get-Command gh -ErrorAction SilentlyContinue
    if ($c) { return $c.Source }
    foreach ($p in @("$env:ProgramFiles\GitHub CLI\gh.exe", "$env:LOCALAPPDATA\Programs\GitHub CLI\gh.exe")) {
        if (Test-Path $p) { return $p }
    }
    return $null
}

Write-Host ""
Write-Host "=== Diario Semilla: guardar clave de DeepSeek en GitHub ===" -ForegroundColor Cyan
Write-Host ""

$gh = Find-Gh
if (-not $gh) {
    Write-Host "Falta GitHub CLI (programa oficial de GitHub). Instalandolo con winget..." -ForegroundColor Yellow
    winget install --id GitHub.cli -e --source winget --accept-package-agreements --accept-source-agreements
    $gh = Find-Gh
    if (-not $gh) { throw "No se pudo instalar GitHub CLI. Instalalo desde https://cli.github.com y vuelve a abrir este archivo." }
}

cmd /c "`"$gh`" auth status >nul 2>&1"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Ahora se abrira el navegador para que inicies sesion en GitHub." -ForegroundColor Yellow
    & $gh auth login --hostname github.com --git-protocol https --web
    if ($LASTEXITCODE -ne 0) { throw "No se completo el inicio de sesion en GitHub." }
}

Write-Host ""
$sec = Read-Host "Pega tu clave de DeepSeek (no se vera al escribir) y pulsa Enter" -AsSecureString
$key = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
if ([string]::IsNullOrWhiteSpace($key)) { throw "No has pegado ninguna clave." }

$key.Trim() | & $gh secret set DEEPSEEK_API_KEY --repo $repo
if ($LASTEXITCODE -ne 0) { throw "GitHub no acepto el secreto." }
$key = $null
Write-Host "Clave guardada en GitHub como DEEPSEEK_API_KEY." -ForegroundColor Green

& $gh workflow run daily.yml --repo $repo
if ($LASTEXITCODE -eq 0) {
    Write-Host "Edicion del dia lanzada. En unos minutos tendras noticias nuevas en la web." -ForegroundColor Green
}
Write-Host ""
Read-Host "Pulsa Enter para cerrar"
