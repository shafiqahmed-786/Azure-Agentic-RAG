// main.bicep — Agentic RAG Studio (Enterprise Azure Edition).
// Subscription-scoped entry point. Creates the resource group, then the
// foundation (always deployed) and the optional pieces behind feature
// toggles. Five deployment profiles are documented in infra/azure/README.md
// and expressed as parameter files (dev = main.bicepparam.example, plus
// profile-*.bicepparam) — there is intentionally one main, not five.
//
// SECURITY NOTES
// - No secret or subscription ID is hardcoded anywhere in this tree.
//   Database admin passwords are @secure() parameters with no default;
//   supply them at deploy time from Key Vault (see README).
// - RBAC is least-privilege managed identity. The app-service and functions
//   modules grant their own identities Key Vault Secrets User. For Storage /
//   AI Search / OpenAI / Cosmos data-plane roles, pass the app identity's
//   object ID as appServicePrincipalId on a second apply (first deploy
//   creates the identity; see README "two-pass RBAC") — or assign the same
//   roles with `az role assignment create` after deployment.
// - Legacy upstream infra lives in infra/ (azd sample) and is untouched;
//   see infra/azure/README.md for legacy-vs-new.
targetScope = 'subscription'

@minLength(1)
@maxLength(64)
@description('Environment name; used in resource naming and the azd-env-name tag.')
param environmentName string

@minLength(1)
@description('Primary location for all resources.')
param location string

@description('Resource group name. Empty = rg-<environmentName>.')
param resourceGroupName string = ''

@description('Extra tags merged into the standard tag set.')
param extraTags object = {}

// --- feature toggles -------------------------------------------------------
@description('Deploy the App Service backend (FastAPI).')
param deployAppService bool = true

@description('Deploy the Consumption-plan Function App (ingestion jobs).')
param deployFunctions bool = false

@description('Deploy AKS (aks profile).')
param deployAks bool = false

@description('Deploy the Azure ML workspace (ml profile).')
param deployMl bool = false

@description('Deploy Service Bus queues (event-driven profile).')
param deployEventDriven bool = false

@description('Deploy Cosmos DB (chat history / agent runs).')
param deployCosmos bool = false

@description('Deploy Azure SQL (legacy parity with the upstream sample).')
param deployAzureSql bool = false

// --- SKUs (override per profile) -------------------------------------------
@description('App Service Plan SKU name.')
param appServiceSkuName string = 'B1'

@description('App Service Plan SKU tier.')
param appServiceSkuTier string = 'Basic'

@description('Azure AI Search SKU.')
param searchSku string = 'basic'

@description('Azure OpenAI SKU.')
param openAiSkuName string = 'S0'

@description('PostgreSQL Flexible Server SKU name.')
param postgresSkuName string = 'Standard_B1ms'

@description('PostgreSQL Flexible Server SKU tier.')
param postgresSkuTier string = 'Burstable'

// --- RBAC principal IDs (second-apply values; see header comment) -----------
@description('Object ID of the App Service system-assigned identity (for Storage/Search/OpenAI/Cosmos data roles). Empty on first deploy.')
param appServicePrincipalId string = ''

@description('Object ID of the Function App system-assigned identity (for the Service Bus Sender role). Empty on first deploy.')
param functionPrincipalId string = ''

// --- secrets (no defaults; supply at deploy time from Key Vault) ------------
@description('PostgreSQL admin password. Supply via --parameters from Key Vault; never commit a value.')
@secure()
param postgresAdminPassword string

@description('Azure SQL admin password. Required only when deployAzureSql is true; supply via --parameters from Key Vault. Any non-empty value is fine when the toggle is off.')
@secure()
param sqlAdminPassword string = ''

var rgName = empty(resourceGroupName) ? 'rg-${environmentName}' : resourceGroupName
var suffix = uniqueString(subscription().id, environmentName, location)
var prefix = toLower('rag${environmentName}')
var tags = union({
  'azd-env-name': environmentName
  app: 'agentic-rag-studio'
  'managed-by': 'bicep'
}, extraTags)

resource rg 'Microsoft.Resources/resourceGroups@2024-03-01' = {
  name: rgName
  location: location
  tags: tags
}

// --- foundation (always deployed) -------------------------------------------
module logAnalytics './modules/log-analytics.bicep' = {
  name: 'log-analytics'
  scope: rg
  params: {
    location: location
    workspaceName: '${prefix}-law-${suffix}'
    tags: tags
    retentionInDays: 30
  }
}

module appInsights './modules/app-insights.bicep' = {
  name: 'app-insights'
  scope: rg
  params: {
    location: location
    appInsightsName: '${prefix}-ai-${suffix}'
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    tags: tags
  }
}

module keyVault './modules/key-vault.bicep' = {
  name: 'key-vault'
  scope: rg
  params: {
    location: location
    vaultName: take('kv${prefix}${suffix}', 24)
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
  }
}

module storage './modules/storage.bicep' = {
  name: 'storage'
  scope: rg
  params: {
    location: location
    storageAccountName: take('st${suffix}', 24)
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    allowSharedKeyAccess: false
    blobContributorPrincipalId: appServicePrincipalId
  }
}

module containerRegistry './modules/container-registry.bicep' = {
  name: 'container-registry'
  scope: rg
  params: {
    location: location
    registryName: take('acr${prefix}${suffix}', 50)
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    sku: 'Basic'
  }
}

module aiSearch './modules/ai-search.bicep' = {
  name: 'ai-search'
  scope: rg
  params: {
    location: location
    searchServiceName: '${prefix}-srch-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    sku: searchSku
    disableLocalAuth: false
    indexContributorPrincipalId: appServicePrincipalId
  }
}

module azureOpenAi './modules/azure-openai.bicep' = {
  name: 'azure-openai'
  scope: rg
  params: {
    location: location
    accountName: '${prefix}-oai-${suffix}'
    customSubDomainName: '${prefix}-oai-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    skuName: openAiSkuName
    disableLocalAuth: false
    openAiUserPrincipalId: appServicePrincipalId
  }
}

module docIntelligence './modules/document-intelligence.bicep' = {
  name: 'document-intelligence'
  scope: rg
  params: {
    location: location
    accountName: '${prefix}-doc-${suffix}'
    customSubDomainName: '${prefix}-doc-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    disableLocalAuth: false
    callerPrincipalId: appServicePrincipalId
  }
}

module postgres './modules/postgres.bicep' = {
  name: 'postgres'
  scope: rg
  params: {
    location: location
    serverName: '${prefix}-pg-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    administratorLoginPassword: postgresAdminPassword
    skuName: postgresSkuName
    skuTier: postgresSkuTier
    allowAzureServices: false
  }
}

// --- optional pieces (feature toggles) ---------------------------------------
module appService './modules/app-service.bicep' = if (deployAppService) {
  name: 'app-service'
  scope: rg
  params: {
    location: location
    planName: '${prefix}-plan-${suffix}'
    appName: '${prefix}-app-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    skuName: appServiceSkuName
    skuTier: appServiceSkuTier
    keyVaultName: keyVault.outputs.vaultName
    appSettings: [
      {
        name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
        value: appInsights.outputs.connectionString
      }
      {
        name: 'AZURE_SEARCH_ENDPOINT'
        value: aiSearch.outputs.endpoint
      }
      {
        name: 'AZURE_OPENAI_ENDPOINT'
        value: azureOpenAi.outputs.endpoint
      }
      {
        name: 'DATABASE_URL'
        value: '@Microsoft.KeyVault(VaultName=${keyVault.outputs.vaultName};SecretName=database-url)'
      }
      {
        name: 'SECRET_KEY'
        value: '@Microsoft.KeyVault(VaultName=${keyVault.outputs.vaultName};SecretName=secret-key)'
      }
    ]
  }
}

module functions './modules/functions.bicep' = if (deployFunctions) {
  name: 'functions'
  scope: rg
  params: {
    location: location
    functionAppName: '${prefix}-func-${suffix}'
    planName: '${prefix}-funcplan-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    storageAccountName: storage.outputs.storageAccountName
    keyVaultName: keyVault.outputs.vaultName
  }
}

module aks './modules/aks.bicep' = if (deployAks) {
  name: 'aks'
  scope: rg
  params: {
    location: location
    clusterName: '${prefix}-aks-${suffix}'
    dnsPrefix: '${prefix}-aks-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    containerRegistryId: containerRegistry.outputs.registryId
    containerRegistryName: containerRegistry.outputs.registryName
  }
}

module machineLearning './modules/machine-learning.bicep' = if (deployMl) {
  name: 'machine-learning'
  scope: rg
  params: {
    location: location
    workspaceName: '${prefix}-ml-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    storageAccountId: storage.outputs.storageAccountId
    keyVaultId: keyVault.outputs.vaultId
    appInsightsId: appInsights.outputs.appInsightsId
    publicNetworkAccess: 'Disabled'
  }
}

module serviceBus './modules/service-bus.bicep' = if (deployEventDriven) {
  name: 'service-bus'
  scope: rg
  params: {
    location: location
    namespaceName: '${prefix}-sb-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    senderPrincipalId: functionPrincipalId
  }
}

module cosmosDb './modules/cosmos-db.bicep' = if (deployCosmos) {
  name: 'cosmos-db'
  scope: rg
  params: {
    location: location
    accountName: '${prefix}-cosmos-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    disableLocalAuth: true
    dataContributorPrincipalId: appServicePrincipalId
  }
}

module azureSql './modules/azure-sql.bicep' = if (deployAzureSql) {
  name: 'azure-sql'
  scope: rg
  params: {
    location: location
    serverName: '${prefix}-sql-${suffix}'
    tags: tags
    logAnalyticsWorkspaceId: logAnalytics.outputs.workspaceId
    administratorLoginPassword: sqlAdminPassword
    allowAzureServices: false
  }
}

output resourceGroupName string = rg.name
output keyVaultUri string = keyVault.outputs.vaultUri
output keyVaultName string = keyVault.outputs.vaultName
output storageBlobEndpoint string = storage.outputs.blobEndpoint
output containerRegistryLoginServer string = containerRegistry.outputs.loginServer
output searchEndpoint string = aiSearch.outputs.endpoint
output openAiEndpoint string = azureOpenAi.outputs.endpoint
output postgresFqdn string = postgres.outputs.fullyQualifiedDomainName
output appServiceHostName string = deployAppService ? appService.outputs.defaultHostName : ''
output appServicePrincipalId string = deployAppService ? appService.outputs.principalId : ''
output functionPrincipalId string = deployFunctions ? functions.outputs.principalId : ''
