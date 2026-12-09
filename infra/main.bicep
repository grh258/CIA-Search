// Infraestructura CIA Knowledge Search en Azure (MVP balanced)
// az deployment group create -g rg-cia-search-ent -f infra/main.bicep -p prefix=ciasearch
targetScope = 'resourceGroup'

@minLength(3)
@maxLength(12)
param prefix string
param location string = resourceGroup().location
param chatModel string = 'gpt-4.1'
param chatModelVersion string = '2025-04-14'
param embedModel string = 'text-embedding-3-large'
param searchLocation string = 'centralus'
@description('Object ID de tu usuario (az ad signed-in-user show --query id -o tsv) para acceder a Redis en desarrollo local. Vacio = no asignar.')
param devObjectId string = 'f41683c2-2e05-4ed6-8abf-3b6684cd043e'

var uniq = uniqueString(resourceGroup().id)
var roles = {
  openaiUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  searchDataContrib: '8ebe5a00-799e-43f5-93ac-243d3dce84a7'
  searchServiceContrib: '7ca78c08-252a-4471-8644-bb5ff32d4ba0'
  blobReader: '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1'
  cogUser: 'a97b65f3-24c7-4388-baec-2e87135dc908'
  acrPull: '7f951dda-4ed3-4680-a7ca-43fe172d538d'
}

resource id 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${prefix}-id'
  location: location
}

resource law 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-law'
  location: location
  properties: { sku: { name: 'PerGB2018' }, retentionInDays: 30 }
}

resource appi 'Microsoft.Insights/components@2020-02-02' = {
  name: '${prefix}-appi'
  location: location
  kind: 'web'
  properties: { Application_Type: 'web', WorkspaceResourceId: law.id }
}

resource st 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: toLower('${prefix}${take(uniq, 8)}')
  location: location
  sku: { name: 'Standard_LRS' }
  kind: 'StorageV2'
  properties: { allowBlobPublicAccess: false, minimumTlsVersion: 'TLS1_2', allowSharedKeyAccess: false }
}
resource blobSvc 'Microsoft.Storage/storageAccounts/blobServices@2023-05-01' = { parent: st, name: 'default' }
resource rawContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-05-01' = {
  parent: blobSvc
  name: 'cia-raw'
}

resource aoai 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: '${prefix}-aoai-${take(uniq, 5)}'
  location: location
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: { customSubDomainName: '${prefix}-aoai-${take(uniq, 5)}', disableLocalAuth: true, publicNetworkAccess: 'Enabled' }
}
resource depEmbed 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: aoai
  name: embedModel
  sku: { name: 'Standard', capacity: 50 }
  properties: { model: { format: 'OpenAI', name: embedModel, version: '1' } }
}
resource depChat 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
  parent: aoai
  name: chatModel
  dependsOn: [depEmbed]
  sku: { name: 'Standard', capacity: 30 }
  properties: { model: { format: 'OpenAI', name: chatModel, version: chatModelVersion } }
}

resource di 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
  name: '${prefix}-di-${take(uniq, 5)}'
  location: location
  kind: 'FormRecognizer'
  sku: { name: 'S0' }
  properties: { customSubDomainName: '${prefix}-di-${take(uniq, 5)}', disableLocalAuth: true, publicNetworkAccess: 'Enabled', networkAcls: { defaultAction: 'Allow', ipRules: [], virtualNetworkRules: [] } }
}

resource search 'Microsoft.Search/searchServices@2024-06-01-preview' = {
  name: '${prefix}-search-${take(uniq, 5)}'
  location: searchLocation
  sku: { name: 'basic' }
  properties: {
    replicaCount: 1
    partitionCount: 1
    semanticSearch: 'standard'
    authOptions: { aadOrApiKey: { aadAuthFailureMode: 'http401WithBearerChallenge' } }
  }
}

resource redis 'Microsoft.Cache/redisEnterprise@2025-07-01' = {
  name: '${prefix}-redis-${take(uniq, 5)}'
  location: location
  sku: {
    name: 'Balanced_B0'
  }
  properties: {
    encryption: {}
    highAvailability: 'Disabled'
    minimumTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
  }
}

resource redisDb 'Microsoft.Cache/redisEnterprise/databases@2025-07-01' = {
  parent: redis
  name: 'default'
  properties: {
    clientProtocol: 'Encrypted'
    clusteringPolicy: 'OSSCluster'
    evictionPolicy: 'VolatileLRU'
    modules: []
    port: 10000
  }
}

resource redisAclApp 'Microsoft.Cache/redisEnterprise/databases/accessPolicyAssignments@2025-04-01' = {
  parent: redisDb
  name: 'app-identity'
  properties: { accessPolicyName: 'default', user: { objectId: id.properties.principalId } }
}

resource redisAclDev 'Microsoft.Cache/redisEnterprise/databases/accessPolicyAssignments@2025-04-01' = if (!empty(devObjectId)) {
  parent: redisDb
  name: 'developer'
  dependsOn: [redisAclApp]
  properties: { accessPolicyName: 'default', user: { objectId: devObjectId } }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: toLower('${prefix}${take(uniq, 8)}')
  location: location
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${prefix}-cae'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: law.properties.customerId, sharedKey: law.listKeys().primarySharedKey }
    }
  }
}

// ---- Roles para la identidad administrada (sin llaves en código) ----
var assignments = [
  { scope: 'aoai', role: roles.openaiUser }
  { scope: 'di', role: roles.cogUser }
  { scope: 'search', role: roles.searchDataContrib }
  { scope: 'search', role: roles.searchServiceContrib }
  { scope: 'st', role: roles.blobReader }
  { scope: 'acr', role: roles.acrPull }
]
resource raAoai 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for a in filter(assignments, x => x.scope == 'aoai'): {
  name: guid(aoai.id, id.id, a.role)
  scope: aoai
  properties: { principalId: id.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', a.role) }
}]
resource raDi 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for a in filter(assignments, x => x.scope == 'di'): {
  name: guid(di.id, id.id, a.role)
  scope: di
  properties: { principalId: id.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', a.role) }
}]
resource raSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for a in filter(assignments, x => x.scope == 'search'): {
  name: guid(search.id, id.id, a.role)
  scope: search
  properties: { principalId: id.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', a.role) }
}]
resource raSt 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for a in filter(assignments, x => x.scope == 'st'): {
  name: guid(st.id, id.id, a.role)
  scope: st
  properties: { principalId: id.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', a.role) }
}]
resource raAcr 'Microsoft.Authorization/roleAssignments@2022-04-01' = [for a in filter(assignments, x => x.scope == 'acr'): {
  name: guid(acr.id, id.id, a.role)
  scope: acr
  properties: { principalId: id.properties.principalId, principalType: 'ServicePrincipal', roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', a.role) }
}]

// ---- API (Container Apps) ----
resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-api'
  location: location
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${id.id}': {} } }
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      ingress: { external: true, targetPort: 8000 }
      registries: [{ server: acr.properties.loginServer, identity: id.id }]
    }
    template: {
      containers: [{
        name: 'api'
        image: 'mcr.microsoft.com/k8se/quickstart:latest' // reemplazado por scripts/deploy.sh
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: [
          { name: 'AZURE_CLIENT_ID', value: id.properties.clientId }
          { name: 'AZURE_OPENAI_ENDPOINT', value: aoai.properties.endpoint }
          { name: 'AZURE_OPENAI_EMBED_DEPLOYMENT', value: embedModel }
          { name: 'AZURE_OPENAI_CHAT_DEPLOYMENT', value: chatModel }
          { name: 'AZURE_SEARCH_ENDPOINT', value: 'https://${search.name}.search.windows.net' }
          { name: 'AZURE_SEARCH_INDEX', value: 'cia-knowledge' }
          { name: 'DOCINTEL_ENDPOINT', value: di.properties.endpoint }
          { name: 'STORAGE_ACCOUNT_URL', value: st.properties.primaryEndpoints.blob }
          { name: 'REDIS_HOST', value: redis.properties.hostName }
          { name: 'REDIS_PORT', value: '10000' }
          { name: 'REDIS_SSL', value: 'true' }
          { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: appi.properties.ConnectionString }
        ]
        probes: [{ type: 'Liveness', httpGet: { path: '/health', port: 8000 } }]
      }]
      scale: {
        minReplicas: 1
        maxReplicas: 5
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: '30' } } }]
      }
    }
  }
}

output apiUrl string = 'https://${api.properties.configuration.ingress.fqdn}'
output acrName string = acr.name
output storageAccount string = st.name
output identityId string = id.id
output identityClientId string = id.properties.clientId
output searchEndpoint string = 'https://${search.name}.search.windows.net'
output openaiEndpoint string = aoai.properties.endpoint
output docintelEndpoint string = di.properties.endpoint
output redisHost string = redis.properties.hostName
output envName string = cae.name
