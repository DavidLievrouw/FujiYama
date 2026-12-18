<#
  Lighthouse on the five pages of a running site (README, "Checks"; M9 post-deploy check).
  Uses Playwright's Chromium and `npx lighthouse`; nothing is installed in the repository.

    .\scripts\lighthouse.ps1 https://fuji-yama.dalion.eu                 # mobile, one run per page
    .\scripts\lighthouse.ps1 https://fuji-yama.dalion.eu -Preset desktop -Runs 3

  Targets (mobile): accessibility, best practices and SEO 100, performance at least 95. Exit code 1 when a target is
  missed. A run that ends with NO_NAVSTART is a Lighthouse hiccup; the script retries up to three times.
#>
param(
    [Parameter(Mandatory)][string]$BaseUrl,
    [ValidateSet("mobile", "desktop")][string]$Preset = "mobile",
    [int]$Runs = 1
)

$ErrorActionPreference = "Stop"
$chrome = Get-ChildItem "$env:LOCALAPPDATA\ms-playwright" -Recurse -Filter chrome.exe -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $chrome) { throw "Playwright's Chromium is missing: run 'uv run playwright install chromium' in cms/ first." }
$env:CHROME_PATH = $chrome.FullName

$pages = [ordered]@{ "/" = "home"; "/training/" = "training"; "/kalender/" = "kalender"; "/over-ons/" = "over ons"; "/contact/" = "contact" }
$work = Join-Path ([IO.Path]::GetTempPath()) "fuji-yama-lighthouse"
New-Item -ItemType Directory -Force $work | Out-Null
$failed = $false

foreach ($path in $pages.Keys) {
    $scores = @()
    foreach ($run in 1..$Runs) {
        $out = Join-Path $work "$($pages[$path] -replace ' ', '-')-$run.json"
        Remove-Item $out -ErrorAction SilentlyContinue
        foreach ($try in 1..3) {
            $arguments = @("--yes", "lighthouse", ($BaseUrl.TrimEnd("/") + $path), "--chrome-flags=--headless --no-sandbox",
                "--output=json", "--output-path=$out", "--quiet", "--only-categories=performance,accessibility,best-practices,seo")
            if ($Preset -eq "desktop") { $arguments += "--preset=desktop" }
            npx @arguments 2>&1 | Out-Null
            if (Test-Path $out) { break }
        }
        if (-not (Test-Path $out)) { Write-Host ("{0,-9} run {1}: no result" -f $pages[$path], $run); $failed = $true; continue }
        $data = Get-Content $out -Raw | ConvertFrom-Json
        $row = [pscustomobject]@{
            Performance   = [int][math]::Round($data.categories.performance.score * 100)
            Accessibility = [int][math]::Round($data.categories.accessibility.score * 100)
            BestPractices = [int][math]::Round($data.categories."best-practices".score * 100)
            Seo           = [int][math]::Round($data.categories.seo.score * 100)
            LcpMs         = [int][math]::Round($data.audits."largest-contentful-paint".numericValue)
            KiB           = [int][math]::Round($data.audits."total-byte-weight".numericValue / 1024)
        }
        $scores += $row
        $missed = ($row.Accessibility -lt 100) -or ($row.BestPractices -lt 100) -or ($row.Seo -lt 100) -or `
            (($Preset -eq "mobile") -and ($row.Performance -lt 95))
        if ($missed) { $failed = $true }
        Write-Host ("{0,-9} run {1}: performance {2,3}  accessibility {3,3}  best practices {4,3}  SEO {5,3}  LCP {6} ms  {7} KiB{8}" -f `
            $pages[$path], $run, $row.Performance, $row.Accessibility, $row.BestPractices, $row.Seo, $row.LcpMs, $row.KiB, $(if ($missed) { "  <-- below target" } else { "" }))
    }
}

Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
if ($failed) { exit 1 }
