param(
    [Parameter(Mandatory = $false)]
    [string]$Message
)

$ErrorActionPreference = "Stop"

# Ensure we are in the repository root
Set-Location -Path $PSScriptRoot

$branch = (git rev-parse --abbrev-ref HEAD).Trim()
$status = git status --porcelain

if (-not $status) {
    Write-Host "No changes to commit. Working tree is clean." -ForegroundColor Yellow
    exit 0
}

Write-Host "Changed files:" -ForegroundColor Cyan
git status --short

if ([string]::IsNullOrWhiteSpace($Message)) {
    $Message = Read-Host "Enter a meaningful commit message"
}

if ([string]::IsNullOrWhiteSpace($Message)) {
    Write-Host "Aborted: commit message cannot be empty." -ForegroundColor Red
    exit 1
}

git add -A
git commit -m $Message

$remotes = git remote
if ($remotes -contains "origin") {
    Write-Host "Pushing commit to origin/$branch ..." -ForegroundColor Cyan
    git push -u origin $branch
    Write-Host "Done! Changes committed and pushed to GitHub." -ForegroundColor Green
} else {
    Write-Host "Committed locally on branch '$branch'. Add a GitHub remote named 'origin' to push." -ForegroundColor Yellow
}
