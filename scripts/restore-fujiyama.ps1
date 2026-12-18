<#
.SYNOPSIS
    Restores a backup made by backup-fujiyama.ps1: the databases and volumes of one run. THIS REPLACES THE CURRENT DATA.

.DESCRIPTION
    Takes the files of one backup run (same timestamp) from the backup folder:
      fujiyama-<stamp>.sql, matomo-<stamp>.sql, fuji-yama-media-<stamp>.tgz, fuji-yama-matomo-config-<stamp>.tgz
    and, in this order:
      1. checks that every file exists (nothing is touched when one is missing) and asks you to type RESTORE;
      2. stops the Fuji-Yama containers that are running;
      3. drops and reloads each database from its dump (the database user and its grants are kept);
      4. empties each volume and extracts its archive as root, so the file owner (UID 10001) is kept;
      5. starts the containers that it stopped.
    When a step fails, the containers stay stopped, so the site never runs on half-restored data. Fix the cause and run
    the script again with the same stamp.

    The MariaDB password is read from the MARIADB_ROOT_PASSWORD environment variable, or prompted for. It is passed to
    the container through MYSQL_PWD only, never on a command line or in a file.

    Take a fresh backup of the current state first when it may still be needed. Never restore a backup of the database
    without the media of the same moment, or the other way around.

    Runs with Windows PowerShell 5.1 and PowerShell 7 (pwsh on Linux); needs the docker CLI.

.PARAMETER Stamp
    The timestamp of the backup run (yyyyMMdd-HHmmss). Default: the newest run in the folder.

.PARAMETER Container
    Name of the MariaDB container. Default: mariadb.

.PARAMETER User
    Database user that may drop and create both databases (default: root).

.PARAMETER Databases
    Databases to restore. Default: fujiyama and matomo.

.PARAMETER Volumes
    Docker volumes to restore. Default: fuji-yama_media and fuji-yama_matomo_config.

.PARAMETER StopContainers
    Containers to stop during the restore and start again afterwards (only those that are running).
    Default: the five Fuji-Yama containers.

.PARAMETER ToolImage
    Image used to run tar on the volumes. Default: the image of the MariaDB container (always present on the host).

.PARAMETER InputDirectory
    Folder with the backup files. Default: .\backup next to this script.

.PARAMETER Force
    Do not ask for the RESTORE confirmation.
#>
[CmdletBinding()]
param(
    [string]$Stamp,
    [string]$Container = 'mariadb',
    [string]$User = 'root',
    [string[]]$Databases = @('fujiyama', 'matomo'),
    [string[]]$Volumes = @('fuji-yama_media', 'fuji-yama_matomo_config'),
    [string[]]$StopContainers = @('fuji-yama-web', 'fuji-yama-jobs', 'fuji-yama-matomo-archiver', 'fuji-yama-matomo', 'fuji-yama-cms'),
    [string]$ToolImage,
    [string]$InputDirectory = (Join-Path $PSScriptRoot 'backup'),
    [switch]$Force
)

$ErrorActionPreference = 'Stop'

foreach ($name in @($User) + $Databases) {
    if ($name -notmatch '^[A-Za-z0-9_]+$') { throw "'$name' is not a plain database or user name." }
}
if (-not (Test-Path $InputDirectory)) { throw "Backup folder '$InputDirectory' does not exist." }
$InputDirectory = (Resolve-Path $InputDirectory).Path

if (-not $Stamp) {
    $Stamp = Get-ChildItem $InputDirectory -Filter "$($Databases[0])-*.sql" |
        ForEach-Object { if ($_.Name -match '-(\d{8}-\d{6})\.sql$') { $Matches[1] } } |
        Sort-Object -Descending | Select-Object -First 1
    if (-not $Stamp) { throw "No backup of '$($Databases[0])' found in '$InputDirectory'." }
}
if ($Stamp -notmatch '^\d{8}-\d{6}$') { throw "Stamp '$Stamp' must look like 20261218-174856." }

$dumps = @{}
foreach ($database in $Databases) {
    $dumps[$database] = Join-Path $InputDirectory "$database-$Stamp.sql"
}
$archives = @{}
foreach ($volume in $Volumes) {
    $name = ($volume -replace '^fuji-yama_', 'fuji-yama-') -replace '_', '-'
    $archives[$volume] = Join-Path $InputDirectory "$name-$Stamp.tgz"
}
foreach ($file in @($dumps.Values) + @($archives.Values)) {
    if (-not (Test-Path $file) -or (Get-Item $file).Length -eq 0) { throw "Backup file '$file' is missing or empty." }
}

if (-not $ToolImage) {
    $ToolImage = (docker inspect --format '{{.Config.Image}}' $Container)
    if ($LASTEXITCODE -ne 0 -or -not $ToolImage) { throw "Container '$Container' was not found." }
}

Write-Host "Backup $Stamp from '$InputDirectory' will REPLACE:"
foreach ($database in $Databases) { Write-Host "  database $database on container $Container" }
foreach ($volume in $Volumes) { Write-Host "  volume   $volume" }
if (-not $Force) {
    $answer = Read-Host -Prompt 'Type RESTORE to continue'
    if ($answer -cne 'RESTORE') { Write-Host 'Cancelled, nothing was changed.'; return }
}

$password = $env:MARIADB_ROOT_PASSWORD
if ([string]::IsNullOrEmpty($password)) {
    $secure = Read-Host -Prompt "Password of '$User' on container '$Container'" -AsSecureString
    $password = [System.Net.NetworkCredential]::new('', $secure).Password
}

$running = @(docker ps --format '{{.Names}}') | Where-Object { $StopContainers -contains $_ }
foreach ($name in $StopContainers) {
    if ($running -contains $name) {
        docker stop $name | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Stopping '$name' failed (exit code $LASTEXITCODE)." }
        Write-Host "Stopped $name"
    }
}

foreach ($database in $Databases) {
    $containerFile = "/tmp/restore-$database-$Stamp.sql"
    try {
        docker cp $dumps[$database] "${Container}:$containerFile"
        if ($LASTEXITCODE -ne 0) { throw "docker cp of '$database' failed (exit code $LASTEXITCODE)." }

        docker exec -e "MYSQL_PWD=$password" $Container mariadb -u $User -e "DROP DATABASE IF EXISTS ``$database``"
        if ($LASTEXITCODE -ne 0) { throw "Dropping '$database' failed (exit code $LASTEXITCODE)." }

        docker exec -e "MYSQL_PWD=$password" $Container sh -c "mariadb -u $User --default-character-set=utf8mb4 < $containerFile"
        if ($LASTEXITCODE -ne 0) { throw "Loading the dump of '$database' failed (exit code $LASTEXITCODE). The database may be empty now: fix the cause and run this script again." }
    }
    finally {
        docker exec $Container rm -f $containerFile | Out-Null
    }
    Write-Host "Restored database $database"
}
$password = $null

foreach ($volume in $Volumes) {
    $archive = Split-Path $archives[$volume] -Leaf
    docker run --rm --user 0 --entrypoint sh -v "${volume}:/data" -v "${InputDirectory}:/backup:ro" `
        $ToolImage -c "find /data -mindepth 1 -delete && tar xzf /backup/$archive -C /data"
    if ($LASTEXITCODE -ne 0) { throw "Restoring volume '$volume' failed (exit code $LASTEXITCODE). Run this script again." }
    Write-Host "Restored volume $volume"
}

# Start in the reverse order of the stop list: the application before the web server.
for ($i = $StopContainers.Count - 1; $i -ge 0; $i--) {
    $name = $StopContainers[$i]
    if ($running -contains $name) {
        docker start $name | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Starting '$name' failed (exit code $LASTEXITCODE)." }
        Write-Host "Started $name"
    }
}
Write-Host "Restore of backup $Stamp complete."
