# Exercise only the disposable GitHub-hosted Windows account.
$ErrorActionPreference = "Stop"
if ($env:GITHUB_ACTIONS -ne "true" -or $env:RUNNER_ENVIRONMENT -ne "github-hosted") {
    throw "This installer test is for a clean GitHub-hosted runner only."
}

$setup = (Resolve-Path "dist\Voltwatch-Windows-x64-Setup.exe").Path
$installDir = Join-Path $env:LOCALAPPDATA "Programs\Voltwatch"
$dataDir = Join-Path $env:LOCALAPPDATA "Voltwatch"
$app = Join-Path $installDir "Voltwatch.exe"
if ((Test-Path $installDir) -or (Test-Path $dataDir)) {
    throw "Existing Voltwatch installation or data found"
}

function Invoke-VoltwatchSetup([string]$Path) {
    $result = Start-Process -FilePath $Path -ArgumentList "/S" -Wait -PassThru
    if ($result.ExitCode -ne 0) { throw "Installer failed with exit code $($result.ExitCode)" }
}

function Get-ProfileHashes {
    foreach ($file in "connection.toml", "history.sqlite3") {
        (Get-FileHash (Join-Path $dataDir $file) -Algorithm SHA256).Hash
    }
}

Invoke-VoltwatchSetup $setup
if (!(Test-Path $app)) { throw "Missing installed app" }
python tests/check_installed_windows.py
if ($LASTEXITCODE -ne 0) { throw "Installed app test failed" }
$before = Get-ProfileHashes

Invoke-VoltwatchSetup $setup
if (!(Test-Path $app) -or (Compare-Object $before (Get-ProfileHashes))) {
    throw "Upgrade lost app, profile or history"
}
Invoke-VoltwatchSetup (Join-Path $installDir "Uninstall.exe")
for ($i = 0; $i -lt 30 -and (Test-Path $app); $i++) { Start-Sleep -Seconds 1 }
if ((Test-Path $app) -or (Compare-Object $before (Get-ProfileHashes))) {
    throw "Uninstall did not remove the app or changed the user's data"
}
