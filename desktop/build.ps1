# Builds CountWell One for Windows: the React app (app\), then the window around it (host\).
# Needs Node.js 20+ and the .NET 10 SDK.
#
#   powershell -ExecutionPolicy Bypass -File desktop\build.ps1
#       -> desktop\out\CountWellOne.exe, to try it (with .NET in out\runtime; -NoRuntime leaves it out)
#
#   powershell -ExecutionPolicy Bypass -File desktop\build.ps1 -Release 1.0.0 [-Publish]
#       -> the installers and the update packages in desktop\releases\ (Velopack), two of each:
#            CountWellOne-win-Setup.exe       small: downloads .NET 10 and WebView2 if the computer lacks them
#            CountWellOne-offline-Setup.exe   everything inside (.NET too): installs without internet
#          Installed apps update themselves from the website (/desktop/updates), which hands over the files of the
#          GitHub releases. -Publish uploads them as the GitHub release v1.0.0 of the private repository.
#          Needs (environment variables of this PowerShell window, never in a file):
#            $env:COUNTWELL_DESKTOP_REPO = "https://github.com/OWNER/REPOSITORY"
#            $env:GITHUB_TOKEN           = a token that can write that repository's releases
#          Each version must be higher than the last (1.0.0, 1.0.1, 1.1.0 …).
#          Not signed yet: Windows shows "Windows protected your PC" (More info → Run anyway). With a code-signing
#          certificate later, add  --signParams "/a /fd sha256 /tr http://timestamp.digicert.com /td sha256 /f cert.pfx /p ..."
#          to the two "vpk pack" lines below.
param([switch]$NoRuntime, [string]$Release = "", [switch]$Publish)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# The two programs it needs, before anything else
$missing = @()
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
  $missing += "Node.js 22 LTS  ->  https://nodejs.org  (then close and reopen PowerShell)"
}
if (-not (Get-Command dotnet -ErrorAction SilentlyContinue) -or -not ((dotnet --list-sdks) -match '^10\.')) {
  $missing += ".NET 10 SDK     ->  https://dotnet.microsoft.com/download/dotnet/10.0  (the SDK, not only the runtime)"
}
if ($missing.Count -gt 0) {
  Write-Host "Install first, then run this again:" -ForegroundColor Yellow
  $missing | ForEach-Object { Write-Host "  - $_" }
  exit 1
}
if ($Release -and $Release -notmatch '^\d+\.\d+\.\d+$') { throw "-Release needs a version like 1.0.0" }
if ($Publish -and -not $Release) { throw "-Publish goes with -Release 1.0.0" }

Write-Host "1/3  React app" -ForegroundColor Cyan
Push-Location (Join-Path $root "app")
if (Test-Path package-lock.json) { npm ci } else { npm install }
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "npm couldn't install the React app's packages (see above)" }
npm run build
# (PowerShell doesn't stop by itself when npm fails: stop here, with the real error above, not later at "app\dist")
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "The React app didn't build: fix the error above (TypeScript names the file and line)" }
Pop-Location

Write-Host "2/3  Copy it into the Windows app" -ForegroundColor Cyan
$target = Join-Path $root "host\app"
if (Test-Path $target) { Remove-Item $target -Recurse -Force }
Copy-Item (Join-Path $root "app\dist") $target -Recurse

# The Windows app into a folder; with .NET 10 copied into its runtime\ folder when $withRuntime
function Build-Windows([string]$out, [bool]$withRuntime) {
  if (Test-Path $out) { Remove-Item $out -Recurse -Force }
  $version = @()
  if ($Release) { $version = @("-p:Version=$Release") }
  dotnet publish (Join-Path $root "host\CountWellOne.csproj") -c Release -r win-x64 -o $out @version
  if ($LASTEXITCODE -ne 0) { throw "dotnet publish failed" }
  if (-not $withRuntime) { return }
  Write-Host "     + .NET 10 in $out\runtime (copied from this computer)" -ForegroundColor Cyan
  $dotnetRoot = Split-Path -Parent (Get-Command dotnet).Source
  function Latest10($folder) {
    Get-ChildItem $folder -Directory | Where-Object { $_.Name -match '^10\.\d+\.\d+$' } |
      Sort-Object { [version]$_.Name } | Select-Object -Last 1
  }
  $parts = @(
    @{ From = "host\fxr"; Name = "host\fxr" },
    @{ From = "shared\Microsoft.NETCore.App"; Name = "shared\Microsoft.NETCore.App" },
    @{ From = "shared\Microsoft.WindowsDesktop.App"; Name = "shared\Microsoft.WindowsDesktop.App" }
  )
  foreach ($part in $parts) {
    $latest = Latest10 (Join-Path $dotnetRoot $part.From)
    if (-not $latest) { throw "No .NET 10 found in $dotnetRoot\$($part.From). Install the .NET 10 SDK." }
    $dest = Join-Path $out "runtime\$($part.Name)\$($latest.Name)"
    New-Item -ItemType Directory -Force -Path $dest | Out-Null
    Copy-Item (Join-Path $latest.FullName "*") $dest -Recurse -Force
  }
  Copy-Item (Join-Path $dotnetRoot "LICENSE.txt") (Join-Path $out "runtime") -ErrorAction SilentlyContinue
  Copy-Item (Join-Path $dotnetRoot "ThirdPartyNotices.txt") (Join-Path $out "runtime") -ErrorAction SilentlyContinue
}

if (-not $Release) {
  Write-Host "3/3  Windows app" -ForegroundColor Cyan
  $out = Join-Path $root "out"
  Build-Windows $out (-not $NoRuntime)
  $exe = Get-Item (Join-Path $out "CountWellOne.exe")
  Write-Host ("CountWellOne.exe: {0:N0} KB" -f ($exe.Length / 1KB))
  Write-Host "Done: $out\CountWellOne.exe" -ForegroundColor Green
  exit 0
}

# ---- A release: installers and update packages (Velopack) ----------------------------------------------
Write-Host "3/3  Windows app $Release, installers" -ForegroundColor Cyan
if (-not (Get-Command vpk -ErrorAction SilentlyContinue)) {
  Write-Host "     installing the Velopack tool (vpk)" -ForegroundColor Cyan
  dotnet tool update -g vpk
  if ($LASTEXITCODE -ne 0) { throw "Couldn't install vpk (dotnet tool update -g vpk)" }
  $env:PATH = "$env:PATH;$env:USERPROFILE\.dotnet\tools"
}
$repo = $env:COUNTWELL_DESKTOP_REPO
$token = $env:GITHUB_TOKEN
if ($Publish -and (-not $repo -or -not $token)) {
  throw "Set `$env:COUNTWELL_DESKTOP_REPO (https://github.com/OWNER/REPOSITORY) and `$env:GITHUB_TOKEN first."
}
$releases = Join-Path $root "releases"
New-Item -ItemType Directory -Force -Path $releases | Out-Null
$icon = Join-Path $root "host\app.ico"

# channel "win": small, .NET and WebView2 downloaded by the installer when missing
# channel "offline": .NET inside (runtime\), installs without internet
$channels = @(
  @{ Name = "win"; Folder = (Join-Path $root "out-win"); Runtime = $false; Extra = @("--framework", "net10.0-x64-desktop,webview2") },
  @{ Name = "offline"; Folder = (Join-Path $root "out-offline"); Runtime = $true; Extra = @() }
)
foreach ($c in $channels) {
  Write-Host "     channel $($c.Name)" -ForegroundColor Cyan
  Build-Windows $c.Folder $c.Runtime
  if ($repo -and $token) {
    # the previous release, so updates can be small (only what changed)
    vpk download github --repoUrl $repo --token $token --channel $c.Name -o $releases
  }
  vpk pack --packId CountWellOne --packVersion $Release --packDir $c.Folder --mainExe CountWellOne.exe `
    --packTitle "CountWell One" --packAuthors "CountWell One" --icon $icon --channel $c.Name -o $releases @($c.Extra)
  if ($LASTEXITCODE -ne 0) { throw "vpk pack failed (channel $($c.Name))" }
  if ($Publish) {
    vpk upload github --repoUrl $repo --token $token --channel $c.Name -o $releases --publish --merge `
      --releaseName "CountWell One $Release" --tag "v$Release"
    if ($LASTEXITCODE -ne 0) { throw "vpk upload failed (channel $($c.Name))" }
  }
}
# What people download from the website: the small installer, as cwo.exe (a copy of CountWellOne-win-Setup.exe
# in the same release; the website's /download page gives this one). Updates don't use it.
$setup = Join-Path $releases "CountWellOne-win-Setup.exe"
$download = Join-Path $releases "cwo.exe"
if (Test-Path $setup) { Copy-Item $setup $download -Force }
if ($Publish) {
  if (-not (Test-Path $download)) { throw "CountWellOne-win-Setup.exe wasn't made, so cwo.exe can't be uploaded." }
  $slug = ($repo -replace '^https://github\.com/', '').TrimEnd('/')
  $headers = @{ Authorization = "Bearer $token"; Accept = "application/vnd.github+json"; "X-GitHub-Api-Version" = "2022-11-28" }
  $rel = Invoke-RestMethod -Headers $headers -Uri "https://api.github.com/repos/$slug/releases/tags/v$Release"
  $old = $rel.assets | Where-Object { $_.name -eq "cwo.exe" }
  if ($old) { Invoke-RestMethod -Method Delete -Headers $headers -Uri "https://api.github.com/repos/$slug/releases/assets/$($old.id)" | Out-Null }
  Invoke-RestMethod -Method Post -Headers $headers -ContentType "application/octet-stream" -InFile $download `
    -Uri "https://uploads.github.com/repos/$slug/releases/$($rel.id)/assets?name=cwo.exe" | Out-Null
  Write-Host "     uploaded cwo.exe (the website's download)" -ForegroundColor Cyan
}
Write-Host "Done: $releases" -ForegroundColor Green
Get-ChildItem $releases | Where-Object { $_.Name -like "*Setup.exe" -or $_.Name -eq "cwo.exe" } | ForEach-Object { Write-Host ("  {0}  {1:N1} MB" -f $_.Name, ($_.Length / 1MB)) }
if (-not $Publish) { Write-Host "Not uploaded: add -Publish to make it the GitHub release v$Release." -ForegroundColor Yellow }
