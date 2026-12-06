# Guía de Usuario — CIA Knowledge Search
## Qué puedes preguntar
- **APIs:** "¿Qué parámetros recibe el endpoint de creación de pedidos?"
- **DAGs:** "¿Qué hace el DAG de carga de clientes y cada cuánto corre?"
- **Lineamientos/plantillas:** "¿Qué plantilla uso para documentar una nueva API?"

## Uso de la API
```bash
# Buscar fragmentos
curl -X POST $API/search -H 'Content-Type: application/json' \
  -d '{"query":"autenticación API pedidos","top_k":5,"doc_type":"api_manual"}'
# Respuesta con citas
curl -X POST $API/ask -H 'Content-Type: application/json' \
  -d '{"query":"¿Cómo autentico una llamada al API de pedidos?","top_k":5}'
```
Filtros: `doc_type` ∈ `api_manual | dag | guideline | template`; `version` (ej. `1.0`).
## Buenas prácticas
Incluye el nombre de la API/DAG en la pregunta; usa filtros cuando conozcas el tipo; verifica siempre la fuente citada `[n]`. Si recibes "No encontré esa información", reformula o solicita que se agregue el documento.
