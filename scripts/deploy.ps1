<#
.SYNOPSIS
  Despliega CIA Knowledge Search en Azure (equivalente a deploy.sh) - Windows PowerShell 5.1+ / PowerShell 7.
.EXAMPLE
  .\scripts\deploy.ps1 -ResourceGroup rg-cia-search-ent -Prefix ciasearch -Location eastus2
.NOTES
  Ejecutar desde la raiz del repo. Requiere Azure CLI (az) y haber hecho 'az login'.
#>
param(
    [Parameter(Mandatory = $true)][string]$ResourceGroup,
    [Parameter(Mandatory = $true)][ValidateLength(3, 12)][string]$Prefix,
    [string]$Location = "eastus2"
)

$ErrorActionPreference = "Continue"   # los errores de az se validan con $LASTEXITCODE

function Invoke-Az {
    # Ejecuta az, falla si el codigo de salida != 0 y devuelve la salida como texto
    $out = & az @args
    if ($LASTEXITCODE -ne 0) { throw "Fallo: az $($args -join ' ')" }
    return ($out -join "`n")
}

if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw "Azure CLI no esta instalado. Instalar: winget install -e --id Microsoft.AzureCLI"
}
if (-not (Test-Path "infra/main.bicep")) {
    throw "Ejecute el script desde la raiz del repositorio (no se encontro infra/main.bicep)."
}

Write-Host ">> Grupo de recursos $ResourceGroup ($Location)"
Invoke-Az group create -n $ResourceGroup -l $Location -o none | Out-Null

Write-Host ">> Desplegando infraestructura (Bicep)..."
$json = Invoke-Az deployment group create -g $ResourceGroup -f infra/main.bicep `
    -p "prefix=$Prefix" --query properties.outputs -o json
$o = $json | ConvertFrom-Json

$acr       = $o.acrName.value
$apiUrl    = $o.apiUrl.value
$envName   = $o.envName.value
$identity  = $o.identityId.value
$clientId  = $o.identityClientId.value
$storage   = $o.storageAccount.value
$redisHost = $o.redisHost.value
$redisName = $redisHost.Split(".")[0]
$tag       = Get-Date -Format "yyyyMMddHHmmss"

Write-Host ">> Construyendo imagenes en ACR ($acr)..."
Invoke-Az acr build -r $acr -t "cia-api:$tag"    --target api    --no-logs . | Out-Null
Invoke-Az acr build -r $acr -t "cia-ingest:$tag" --target ingest --no-logs . | Out-Null

Write-Host ">> Actualizando API..."
Invoke-Az containerapp update -g $ResourceGroup -n "$Prefix-api" --image "$acr.azurecr.io/cia-api:$tag" -o none | Out-Null

Write-Host ">> Job de ingesta..."
$jobName  = "$Prefix-ingest"
$image    = "$acr.azurecr.io/cia-ingest:$tag"

& az containerapp job show -g $ResourceGroup -n $jobName -o none 2>$null
if ($LASTEXITCODE -ne 0) {
    $jobArgs = @(
        "containerapp", "job", "create", "-g", $ResourceGroup, "-n", $jobName,
        "--environment", $envName, "--trigger-type", "Manual", "--replica-timeout", "3600",
        "--replica-retry-limit", "1",
        "--replica-completion-count", "1",
        "--parallelism", "1",
        "--image", $image,
        "--registry-server", "$acr.azurecr.io", "--registry-identity", $identity,
        "--mi-user-assigned", $identity, "--cpu", "1", "--memory", "2Gi",
        "--env-vars",
        "AZURE_CLIENT_ID=$clientId",
        "AZURE_OPENAI_ENDPOINT=$($o.openaiEndpoint.value)",
        "AZURE_SEARCH_ENDPOINT=$($o.searchEndpoint.value)",
        "AZURE_SEARCH_INDEX=cia-knowledge",
        "DOCINTEL_ENDPOINT=$($o.docintelEndpoint.value)",
        "STORAGE_ACCOUNT_URL=https://$storage.blob.core.windows.net",
        "REDIS_HOST=$redisHost",
        "REDIS_PORT=10000",
        "-o", "none"
    )
    Invoke-Az @jobArgs | Out-Null
} else {
    Invoke-Az containerapp job update -g $ResourceGroup -n $jobName --replica-retry-limit 1 --replica-completion-count 1 --parallelism 1 --image $image -o none | Out-Null
}

Write-Host ""
Write-Host "Despliegue completo." -ForegroundColor Green
Write-Host "API: $apiUrl"
Write-Host ""
Write-Host "Siguientes pasos:"
Write-Host "  1) Crear indice (una vez):   python -m src.ingest.create_index"
Write-Host "  2) Subir documentos:         az storage blob upload-batch --auth-mode login --account-name $storage -d cia-raw -s data/raw"
Write-Host "  3) Ejecutar ingesta:         az containerapp job start -g $ResourceGroup -n $jobName"
