<#
.SYNOPSIS
    Backs up the Fuji-Yama databases (site and Matomo) and volumes (media and Matomo configuration) in one run.

.DESCRIPTION
    Writes, next to this script by default, into backup\ :
      fujiyama-<stamp>.sql, matomo-<stamp>.sql, fuji-yama-media-<stamp>.tgz, fuji-yama-matomo-config-<stamp>.tgz

    The MariaDB password is read from the MARIADB_ROOT_PASSWORD environment variable, or prompted for. It is passed to
    the container through MYSQL_PWD only, never on a command line or in a file.

    The dumps are written inside the MariaDB container and copied out (shell redirection would re-encode them). The
    volumes are archived as root so that the file owner (UID 10001) is kept; restore them the same way.

    The dump of the site contains accounts, password hashes, two-factor secrets and visitor messages: keep the backup
    folder private (it is created with owner-only access on Linux). Take a backup before every update with migrations
    and before any seed reset. Procedure to restore: README, "Backup and restore".

    Runs with Windows PowerShell 5.1 and PowerShell 7 (pwsh on Linux); needs the docker CLI.

.PARAMETER Container
    Name of the MariaDB container. Default: mariadb.

.PARAMETER User
    Database user that may dump both databases (default: root).

.PARAMETER Databases
    Databases to dump, one file each. Default: fujiyama and matomo.

.PARAMETER Volumes
    Docker volumes to archive. Default: fuji-yama_media and fuji-yama_matomo_config.

.PARAMETER SkipMissingVolumes
    Warn instead of failing when a volume does not exist yet (before the first deployment).

.PARAMETER ToolImage
    Image used to run tar on the volumes. Default: the image of the MariaDB container (always present on the host).

.PARAMETER OutputDirectory
    Folder for the backup files. Default: .\backup next to this script.
#>
[CmdletBinding()]
param(
    [string]$Container = 'mariadb',
    [string]$User = 'root',
    [string[]]$Databases = @('fujiyama', 'matomo'),
    [string[]]$Volumes = @('fuji-yama_media', 'fuji-yama_matomo_config'),
    [switch]$SkipMissingVolumes,
    [string]$ToolImage,
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'backup')
)

$ErrorActionPreference = 'Stop'

$password = $env:MARIADB_ROOT_PASSWORD
if ([string]::IsNullOrEmpty($password)) {
    $secure = Read-Host -Prompt "Password of '$User' on container '$Container'" -AsSecureString
    $password = [System.Net.NetworkCredential]::new('', $secure).Password
}

New-Item -ItemType Directory -Force -Path $OutputDirectory | Out-Null
$OutputDirectory = (Resolve-Path $OutputDirectory).Path
if ($IsLinux) { chmod 700 $OutputDirectory }

if (-not $ToolImage) {
    $ToolImage = (docker inspect --format '{{.Config.Image}}' $Container)
    if ($LASTEXITCODE -ne 0 -or -not $ToolImage) { throw "Container '$Container' was not found." }
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$written = @()

foreach ($database in $Databases) {
    $target = Join-Path $OutputDirectory "$database-$stamp.sql"
    $containerFile = "/tmp/$database-$stamp.sql"
    try {
        docker exec -e "MYSQL_PWD=$password" $Container mariadb-dump -u $User --single-transaction `
            --default-character-set=utf8mb4 --routines --triggers --hex-blob --databases $database "--result-file=$containerFile"
        if ($LASTEXITCODE -ne 0) { throw "mariadb-dump of '$database' failed (exit code $LASTEXITCODE)." }

        docker cp "${Container}:$containerFile" $target
        if ($LASTEXITCODE -ne 0) { throw "docker cp of '$database' failed (exit code $LASTEXITCODE)." }
    }
    finally {
        docker exec $Container rm -f $containerFile | Out-Null
    }

    if (-not (Test-Path $target) -or (Get-Item $target).Length -eq 0) { throw "The dump '$target' is missing or empty." }
    # mariadb-dump ends a complete file with this line; a cut-off dump does not have it.
    if (-not (Get-Content $target -Tail 3 | Where-Object { $_ -match '^-- Dump completed' })) { throw "The dump '$target' is incomplete." }
    $written += $target
}
$password = $null

foreach ($volume in $Volumes) {
    docker volume inspect $volume *> $null
    if ($LASTEXITCODE -ne 0) {
        if ($SkipMissingVolumes) { Write-Warning "Volume '$volume' does not exist: skipped."; continue }
        throw "Volume '$volume' does not exist. Use -SkipMissingVolumes before the first deployment."
    }
    $name = ($volume -replace '^fuji-yama_', 'fuji-yama-') -replace '_', '-'
    $archive = "$name-$stamp.tgz"
    docker run --rm --user 0 --entrypoint tar -v "${volume}:/data:ro" -v "${OutputDirectory}:/backup" `
        $ToolImage czf "/backup/$archive" -C /data .
    if ($LASTEXITCODE -ne 0) { throw "Archiving volume '$volume' failed (exit code $LASTEXITCODE)." }
    $target = Join-Path $OutputDirectory $archive
    if (-not (Test-Path $target) -or (Get-Item $target).Length -eq 0) { throw "The archive '$target' is missing or empty." }
    $written += $target
}

foreach ($file in $written) {
    Write-Host ("{0}  ({1} KB)" -f $file, [math]::Round((Get-Item $file).Length / 1KB))
}
Write-Host "Backup complete: $($written.Count) files, stamp $stamp."
