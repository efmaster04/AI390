# BELDESK_SKIP_INSTALL=1 kurulum ve sanal ortam olusturma adimlarini atlar.
# BELDESK_PYTHON bir Python calistirilabilir dosyasi secer. Kurulum atlanirsa dogrudan kullanilir.
$ErrorActionPreference = 'Stop'

function Assert-Python([string[]]$Command) {
    $executable = $Command[0]
    $prefix = @($Command | Select-Object -Skip 1)
    if (-not (Get-Command $executable -CommandType Application -ErrorAction SilentlyContinue)) {
        throw 'Python 3.11 or newer is required.'
    }
    & $executable @prefix -I -c 'import sys; sys.exit(sys.version_info < (3, 11))'
    if ($LASTEXITCODE -ne 0) {
        throw 'Python 3.11 or newer is required.'
    }
}

Push-Location (Join-Path $PSScriptRoot '..')
$exitCode = 1
try {
    $python = '.\.venv\Scripts\python.exe'
    $pythonPrefix = @()
    $skipInstall = $env:BELDESK_SKIP_INSTALL -eq '1'
    if ($skipInstall -or -not (Test-Path -LiteralPath '.venv' -PathType Container)) {
        if ($env:BELDESK_PYTHON) {
            $basePython = $env:BELDESK_PYTHON
            $basePrefix = @()
        } elseif ($skipInstall -and (Test-Path -LiteralPath $python -PathType Leaf)) {
            $basePython = $python
            $basePrefix = @()
        } elseif (Get-Command py -CommandType Application -ErrorAction SilentlyContinue) {
            $basePython = 'py'
            $basePrefix = @('-3.13')
            & $basePython @basePrefix -I -c 'pass' *> $null
            if ($LASTEXITCODE -ne 0) {
                $basePrefix = @('-3')
            }
        } else {
            $basePython = 'python'
            $basePrefix = @()
        }
        if ($skipInstall) {
            $python = $basePython
            $pythonPrefix = $basePrefix
        } else {
            Assert-Python (@($basePython) + $basePrefix)
            & $basePython @basePrefix -m venv .venv
            if ($LASTEXITCODE -ne 0) {
                throw 'Could not create .venv.'
            }
        }
    }
    Assert-Python (@($python) + $pythonPrefix)
    if (-not $skipInstall) {
        & $python -I -c 'from importlib.util import find_spec; import sys; sys.exit(not all(map(find_spec, ("requests", "pytest", "mcp"))))'
        if ($LASTEXITCODE -ne 0) {
            & $python -m pip install -r requirements.txt
            if ($LASTEXITCODE -ne 0) {
                throw 'Could not install requirements.txt.'
            }
        }
    }

    # .env satirlarini veri olarak oku. Degerleri yorumlayiciya komut olarak verme.
    $loaded = @{}
    if (Test-Path -LiteralPath '.env' -PathType Leaf) {
        foreach ($line in (Get-Content -LiteralPath '.env' -Encoding UTF8)) {
            if ($line -cnotmatch '^\s*(?:export\s+)?([a-zA-Z_][a-zA-Z_0-9]*)\s*=\s*(.*)$') {
                continue
            }
            $name = $Matches[1]
            $value = $Matches[2]
            if ($loaded.ContainsKey($name) -or $null -ne [Environment]::GetEnvironmentVariable($name, 'Process')) {
                continue
            }
            if ($value.StartsWith('#')) {
                [Environment]::SetEnvironmentVariable($name, '', 'Process')
                $loaded[$name] = $true
            } elseif ($value -match "^'([^']*)'\s*(#.*)?$" -or
                $value -match '^"([^"]*)"\s*(#.*)?$' -or
                $value -match '^([^\s#]*)(\s+#.*|\s*)$') {
                [Environment]::SetEnvironmentVariable($name, $Matches[1], 'Process')
                $loaded[$name] = $true
            }
        }
    }

    $provider = 'gemini'
    if ([string]::IsNullOrWhiteSpace($env:GEMINI_API_KEY)) {
        [Console]::Error.WriteLine('Warning: GEMINI_API_KEY is unavailable. Running with the offline scripted provider.')
        $provider = 'scripted'
    }
    $retrieval = 'auto'
    if (-not (Test-Path -LiteralPath 'data/index/beldesk.sqlite' -PathType Leaf)) {
        $retrieval = 'bm25'
    }
    $caseId = 'UC2'
    if ($args.Count -gt 0 -and $args[0] -ne '') {
        $caseId = $args[0]
    }
    $caseArgs = @($args | Select-Object -Skip 1)
    & $python @pythonPrefix -m scripts.run_usecase $caseId @caseArgs --provider $provider --retrieval $retrieval
    $exitCode = $LASTEXITCODE
} finally {
    Pop-Location
}
exit $exitCode
