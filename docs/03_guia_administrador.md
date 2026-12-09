# Guía de Administrador
## Despliegue
```bash
az login
./scripts/deploy.sh rg-cia-search-ent ciasearch eastus2
pip install -r requirements.txt && cp .env.example .env   # completar endpoints (salida del deploy)
python -m src.ingest.create_index                          # crear índice (una vez)
az storage blob upload-batch --auth-mode login --account-name <storage> -d cia-raw -s data/raw
az containerapp job start -g rg-cia-search-ent -n ciasearch-ingest
```
Tu usuario necesita rol *Search Service Contributor* + *Search Index Data Contributor* en el Search y *Storage Blob Data Contributor* en el Storage para operar desde local.
## Operación
- **Agregar/actualizar documentos:** subir al Blob y ejecutar el job; la re-ingesta es idempotente y bump de `corpus_version` invalida el caché de consultas.
- **Versionado:** pasar `version` al indexar (`index_document(name, data, version="2.0")`) para convivir múltiples versiones.
- **Escalado:** API → `maxReplicas`; Search → réplicas (QPS) / particiones (volumen); Azure Managed Redis → subir SKU si el caché crece.
- **Costos:** revisar Azure Cost Management; el mayor costo fijo es AI Search + Redis. Pausar/eliminar el resource group al terminar la evaluación académica (`az group delete -n rg-cia-search`).
- **Troubleshooting:** 401 → revisar roles RBAC; índice vacío → revisar logs del job; respuestas desactualizadas → verificar `corpus_version` en Redis.
