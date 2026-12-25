# Включает git-хуки проекта.
#
#   pwsh -File .githooks\install.ps1
#
# Хуки лежат в .githooks и вызываются git напрямую, поэтому на Windows нужен
# python в PATH: git запускает их как `python .githooks/pre-commit`.

$ErrorActionPreference = 'Stop'
$repoRoot = Split-Path -Parent $PSScriptRoot

Push-Location $repoRoot
try {
    git config core.hooksPath .githooks
    if ($LASTEXITCODE -ne 0) { throw 'не удалось выставить core.hooksPath' }

    Write-Host '✓ core.hooksPath = .githooks'

    # Формат коммита начинается с `#`, а штатный cleanup git вырезает строки-комментарии.
    # Меняем символ комментария на `;`: тогда шаблон редактора (`; Please enter...`)
    # вычищается обычным cleanup, а заголовок `#<issue> ...` остаётся на месте.
    git config core.commentChar ";"
    if ($LASTEXITCODE -ne 0) { throw 'не удалось выставить core.commentChar' }
    git config commit.cleanup strip
    if ($LASTEXITCODE -ne 0) { throw 'не удалось выставить commit.cleanup' }
    Write-Host '✓ core.commentChar = ; , commit.cleanup = strip'

    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        Write-Warning 'python не найден в PATH: git не сможет запускать хуки. Поставь Python 3.'
    }
    else {
        Write-Host "  python: $($python.Source)"
    }

    # Проверка, что хуки действительно исполняемые (для git-bash / unix)
    if ($IsLinux -or $IsMacOS) {
        Get-ChildItem (Join-Path $PSScriptRoot '*') -File |
            Where-Object { $_.Name -notlike '*.ps1' } |
            ForEach-Object { & chmod +x $_.FullName }
        Write-Host '  +x проставлен'
    }

    Write-Host ''
    Write-Host 'Проверка: попробуй закоммитить в dev — хук должен отказать.' -ForegroundColor Cyan
}
finally {
    Pop-Location
}
