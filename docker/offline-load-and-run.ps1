$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
# Use the same fail-closed Linux Docker installation flow through WSL.
# Never duplicate upgrade logic here (which previously removed the old container without backup).
if (-not (Get-Command wsl -ErrorAction SilentlyContinue)) {
    throw '需要 WSL、Python 3 和已集成的 Docker Desktop。请在 WSL 运行 bash load-and-run.sh。'
}
$WslPath = (wsl wslpath -u $PSScriptRoot).Trim()
wsl bash -c 'cd "$1" && exec bash load-and-run.sh' -- $WslPath
if ($LASTEXITCODE -ne 0) { throw '离线安装未通过，请按 OFFLINE_OPERATIONS.md 检查。' }
