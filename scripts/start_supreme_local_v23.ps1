# Start only on a private, authorized Windows computer. No service/task creation.
# Run from the dedicated research branch checkout; no secrets are saved to disk.
[CmdletBinding()]
param(
    [switch]$Run,
    [switch]$InstallDependencies
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root '.supreme-v23-venv\Scripts\python.exe'
$Names = @('SUPREME_RESEARCH_DATABASE_URL','APCA_API_KEY_ID','APCA_API_SECRET_KEY')
$Injected = @()
function Read-PrivateEnvironmentVariable([string]$Name) {
    $Secure = Read-Host "Enter existing $Name (hidden; not saved)" -AsSecureString
    $Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secure)
    try {
        [Environment]::SetEnvironmentVariable($Name, [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr), 'Process')
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
        $Secure.Dispose()
    }
}
Push-Location $Root
try {
    if ($InstallDependencies) {
        if (!(Test-Path $Python)) {
            python -m venv '.supreme-v23-venv'
            if ($LASTEXITCODE -ne 0) { throw 'Python virtual environment setup failed.' }
        }
        & $Python -m pip install 'psycopg[binary]>=3.2,<4' 'tzdata>=2025.1'
        if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
    }
    if (!(Test-Path $Python)) { throw 'Virtual environment missing. First run with -InstallDependencies.' }
    if ($Run -and [DateTime]::UtcNow -lt [DateTime]::Parse('2027-01-01T05:00:00Z').ToUniversalTime()) {
        throw 'January pilot not open. Run preflight now; start capture January 1 or later.'
    }
    foreach ($Name in $Names) {
        if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($Name,'Process'))) {
            $Injected += $Name
            Read-PrivateEnvironmentVariable $Name
        }
    }
    if ($Run) {
        & $Python -m backend.supreme.local_scheduler_v23 --run
    } else {
        & $Python -m backend.supreme.local_scheduler_v23 --preflight
    }
    if ($LASTEXITCODE -ne 0) { throw 'Research runner exited safely; inspect the non-secret status above.' }
} finally {
    foreach ($Name in $Injected) { [Environment]::SetEnvironmentVariable($Name,$null,'Process') }
    Pop-Location
}
