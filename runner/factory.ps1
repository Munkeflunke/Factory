<#
Local Factory commands. Use through factory.cmd in the repository root.
Starting the runner authorizes paid Codex launches within the limits below.
#>
param(
    [Parameter(Position = 0)][string]$Command = 'help',
    [string]$BaseBranch = 'factory-builds',
    [ValidateRange(1, 100)][int]$RequestLimit = 60
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$root = Join-Path $env:LOCALAPPDATA 'Factory\runner\repo-1496670785'
$conf = Join-Path $root 'basic-b-compose.conf'
$settings = Join-Path $repo '..\..\factory\.env'
$image = 'factory-agent:0.177.4-usage'
$temp = '/tmp/factory-update-' + [guid]::NewGuid().ToString('N')

function Test-Exit([string]$What) { if ($LASTEXITCODE) { throw "$What failed" } }

function Get-Runner {
    $listener = Get-NetTCPConnection -LocalPort 8787 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $listener) { return }
    $found = Get-CimInstance Win32_Process -Filter "ProcessId=$($listener.OwningProcess)"
    if ($found.CommandLine -notlike '*runner serve*' -or $found.CommandLine -notlike "*$root*") {
        throw "Port 8787 belongs to another program (process $($found.ProcessId))"
    }
    $found
}

function Read-Database([string]$Query) {
    $code = @'
import os, pathlib, sqlite3, sys
p = pathlib.Path(os.environ["LOCALAPPDATA"]) / "Factory/runner/repo-1496670785/data/runner.sqlite3"
db = sqlite3.connect(p.as_uri() + "?mode=ro", uri=True)
for row in db.execute(sys.argv[1]):
    print(*row, sep=" | ")
'@
    $file = Join-Path $env:TEMP ('factory-' + [guid]::NewGuid().ToString('N') + '.py')
    try {
        [IO.File]::WriteAllText($file, $code)
        python -I -B $file $Query
        Test-Exit 'Reading the runner database'
    } finally { Remove-Item -LiteralPath $file -ErrorAction SilentlyContinue }
}

function Invoke-Models([string[]]$Arguments) {
    Push-Location $repo
    try { python -B -m runner.models @Arguments ; Test-Exit 'Reading the model settings' } finally { Pop-Location }
}

function Assert-Idle {
    $busy = Read-Database "SELECT COUNT(*) FROM runs WHERE status IN ('queued','running')"
    if ("$busy" -ne '0') { throw 'A build is queued or running. Wait until it finishes.' }
}

function Test-N8n {
    try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 http://127.0.0.1:5680/healthz).StatusCode -eq 200 } catch { $false }
}

function Wait-N8n {
    foreach ($try in 1..60) { if (Test-N8n) { return }; Start-Sleep -Seconds 2 }
    throw 'n8n did not become ready'
}

function Start-Factory([bool]$Check) {
Write-Output '1. Checking'
if ($BaseBranch -notmatch '^[A-Za-z0-9][A-Za-z0-9_-]*$') { throw 'Invalid branch name' }
foreach ($file in $conf, $settings, (Join-Path $root 'checkout\.git')) {
    if (-not (Test-Path -LiteralPath $file)) { throw "Missing $file" }
}
$settings = (Resolve-Path -LiteralPath $settings).Path
docker image inspect $image --format 'Agent image found' ; Test-Exit "Finding $image"
$found = git -C $repo ls-remote --heads origin "refs/heads/$BaseBranch" ; Test-Exit 'Reading GitHub'
if (-not $found) { throw "Branch $BaseBranch does not exist on GitHub" }
Assert-Idle
$python = (Get-Command python).Source
$old = Get-Runner
if ($old) { Write-Output "Current runner: process $($old.ProcessId)" }
if (-not (Test-N8n)) {
    if ($Check) { throw 'n8n is stopped. factory start will start it.' }
    Write-Output 'Starting n8n'
    docker start factory-n8n | Out-Null ; Test-Exit 'Starting n8n'
    Wait-N8n
}
docker exec factory-n8n mkdir -p $temp ; Test-Exit 'Reaching n8n'
try {
    foreach ($file in 'n8n\update-workflows.cjs', 'n8n\workflows\01-refine-issues.json', 'n8n\workflows\basic-b\05-collect-runner-results.json',
                      'n8n\workflows\basic-b\06-review-pull-requests.json') {
        docker cp -q (Join-Path $repo $file) "factory-n8n:$temp/" ; Test-Exit "Copying $file"
    }
    docker exec factory-n8n node "$temp/update-workflows.cjs" prepare $temp ; Test-Exit 'Comparing workflows'
    if ($Check) { Write-Output 'All checks passed. Nothing was changed.'; return }

    Write-Output '2. Stopping the runner'
    if ($old) { Stop-Process -Id $old.ProcessId -Confirm:$false }

    Write-Output '3. Updating workflows 01, 05 and 06'
    docker exec factory-n8n n8n import:workflow "--input=$temp/update.json" | Out-Null ; Test-Exit 'Workflow import'
    foreach ($id in (docker exec factory-n8n cat "$temp/ids")) {
        docker exec factory-n8n n8n publish:workflow "--id=$id" | Out-Null ; Test-Exit "Publishing $id"
    }
    docker exec factory-n8n node "$temp/update-workflows.cjs" verify $temp ; Test-Exit 'Verifying workflows'
} finally {
    docker exec -u 0 factory-n8n rm -rf $temp
}

Write-Output '4. Restarting n8n'
$lines = @(Get-Content -LiteralPath $conf | Where-Object { $_ -notmatch '^FACTORY_(BASE_BRANCH|REVIEW_MODEL|REFINEMENT_MODEL)=' }) +
    "FACTORY_BASE_BRANCH=$BaseBranch" + @(Invoke-Models)
[IO.File]::WriteAllLines($conf, [string[]]$lines)
docker compose --project-directory $repo -f (Join-Path $repo 'docker-compose.yml') --env-file $conf up -d --no-build --force-recreate n8n
Test-Exit 'Restarting n8n'
Wait-N8n

Write-Output '5. Starting the runner'
$log = Join-Path $root ('data\runner-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$arguments = @('-B', '-m', 'runner', 'serve', "`"$root`"", '--model-settings', "`"$settings`"", '--enable-build',
    '--allow-fix', '--until-done', '--request-limit', $RequestLimit, '--base-branch', $BaseBranch)
$process = Start-Process -FilePath $python -ArgumentList $arguments -WorkingDirectory $repo -WindowStyle Hidden `
    -RedirectStandardError "$log.log" -RedirectStandardOutput "$log.out" -PassThru
Start-Sleep -Seconds 3
if ($process.HasExited) { Get-Content "$log.log" -Tail 5; throw 'The runner stopped at startup' }
foreach ($port in 8787, 8788) {
    $open = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue
    if (-not $open) { throw "Port $port is not open" }
}
Write-Output "Factory is live. Runner process $($process.Id), deliveries go to $BaseBranch."
Write-Output "Log: $log.log"
}

function Stop-Factory {
    $old = Get-Runner
    if ($old) {
        Assert-Idle
        Stop-Process -Id $old.ProcessId -Confirm:$false
        Write-Output "Runner stopped (process $($old.ProcessId))"
    } else { Write-Output 'Runner was not running' }
    docker stop factory-n8n | Out-Null ; Test-Exit 'Stopping n8n'
    Write-Output 'n8n stopped. Nothing is polling GitHub.'
}

function Show-Status {
    $current = Get-Runner
    if ($current) {
        $branch = if ($current.CommandLine -match '--base-branch (\S+)') { $Matches[1] } else { 'main' }
        Write-Output "Runner   running (process $($current.ProcessId), since $($current.CreationDate.ToString('dd MMM HH:mm')))"
        Write-Output "Delivers $branch"
        if ($current.CommandLine -notlike '*--until-done*') { Write-Output '         This is the OLD version. Run: factory restart' }
    } else { Write-Output 'Runner   stopped' }
    Write-Output ('n8n      ' + $(if (Test-N8n) { 'running at http://localhost:5680' } else { 'stopped' }))
    Write-Output 'Latest runs (task | status | updated UTC | reason)'
    $runs = Read-Database "SELECT task_id, status, substr(updated_at,1,16), COALESCE(substr(json_extract(result,'$.reason'),1,120),'') FROM runs ORDER BY updated_at DESC LIMIT 5"
    if ($runs) { $runs | ForEach-Object { "  $_" } } else { '  none' }
    Write-Output 'Model use per issue (estimated cost, refinement not included)'
    $usage = Invoke-Models (Join-Path $root 'data\runner.sqlite3')
    if ($usage) { $usage | ForEach-Object { "  $_" } } else { '  none' }
}

function Show-Logs {
    $log = Get-ChildItem (Join-Path $root 'data\*.log') | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $log) { throw 'No log found' }
    Write-Output $log.FullName
    Get-Content -LiteralPath $log.FullName -Tail 30
}

function Install-Command {
    $path = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (($path -split ';') -contains $repo) { Write-Output 'Already installed'; return }
    [Environment]::SetEnvironmentVariable('Path', ($path.TrimEnd(';') + ';' + $repo), 'User')
    Write-Output 'Installed. Open a new terminal, then use: factory start'
}

try {
    switch ($Command.ToLowerInvariant()) {
        'start' {
            if (Get-Runner) { Write-Output 'The runner is already running. Use: factory restart'; exit 1 }
            Start-Factory $false
        }
        'restart' { Start-Factory $false }
        'check' { Start-Factory $true }
        'stop' { Stop-Factory }
        'status' { Show-Status }
        'logs' { Show-Logs }
        'install' { Install-Command }
        default {
            Write-Output @'
factory start     Start n8n and the runner
factory restart   Apply changes and restart everything
factory stop      Stop the runner and n8n
factory status    Show what is running and the latest builds
factory check     Test the setup without changing anything
factory logs      Show the latest runner log
factory install   Make "factory" work from any folder
'@
            if ($Command -notin 'help', '-h', '--help', '/?') { exit 1 }
        }
    }
} catch {
    Write-Host "Stopped: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
