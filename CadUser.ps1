# Execute na raiz do repositório. O Flask solicita as credenciais sem exibi-las.
$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "================================"
Write-Host "       CADASTRO DE USUARIO"
Write-Host "================================"
Write-Host "1 - Gerente"
Write-Host "2 - Operador"
Write-Host ""

$roles = @{
    "1" = "gerente"
    "2" = "operador"
}
$choice = Read-Host "Selecione o perfil (1 ou 2)"
if (-not $roles.ContainsKey($choice)) {
    Write-Host "Opcao invalida." -ForegroundColor Red
    exit 1
}

$env:FLASK_APP = "run.py"
python -m flask --app $env:FLASK_APP create-user --role $roles[$choice]
if ($LASTEXITCODE -ne 0) {
    Write-Host "Falha ao cadastrar usuario." -ForegroundColor Red
    exit $LASTEXITCODE
}
