// functions.bicep — Consumption-plan Function App (RQ-worker replacement /
// ingestion jobs). Identity-based storage connection: the app authenticates
// to its storage account with its system-assigned managed identity
// (AzureWebJobsStorage__accountName), so no storage key is stored anywhere.
// The storage account name is supplied by the caller (storage module).
@description('Azure region.')
param location string

@description('Function App name (globally unique).')
param functionAppName string

@description('Consumption plan name.')
param planName string

@description('Tags applied to both resources.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('Storage account name used for AzureWebJobsStorage (identity-based).')
param storageAccountName string

@description('App settings as name/value pairs. Use Key Vault references for secrets.')
param appSettings array = []

@description('Key Vault name the function identity needs Secrets User on. Empty = no assignment.')
param keyVaultName string = ''

resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: planName
  location: location
  tags: tags
  kind: 'functionapp'
  sku: {
    name: 'Y1'
    tier: 'Dynamic'
  }
  properties: {
    reserved: true
  }
}

resource func 'Microsoft.Web/sites@2023-12-01' = {
  name: functionAppName
  location: location
  tags: tags
  kind: 'functionapp,linux'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.12'
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: concat([
        {
          name: 'AzureWebJobsStorage__accountName'
          value: storageAccountName
        }
        {
          name: 'AzureWebJobsStorage__credential'
          value: 'managedidentity'
        }
        {
          name: 'FUNCTIONS_EXTENSION_VERSION'
          value: '~4'
        }
        {
          name: 'FUNCTIONS_WORKER_RUNTIME'
          value: 'python'
        }
      ], appSettings)
    }
  }
}

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = if (!empty(keyVaultName)) {
  name: keyVaultName
}

// Key Vault Secrets User (4633458b-17de-408a-b874-0445c86b69e6) for the function identity.
resource secretsUserAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(keyVaultName)) {
  name: guid(kv.id, func.identity.principalId, '4633458b-17de-408a-b874-0445c86b69e6')
  scope: kv
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')
    principalId: func.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: func
  properties: {
    workspaceId: logAnalyticsWorkspaceId
    logs: [
      {
        categoryGroup: 'allLogs'
        enabled: true
      }
    ]
    metrics: [
      {
        category: 'AllMetrics'
        enabled: true
      }
    ]
  }
}

output functionAppId string = func.id
output functionAppName string = func.name
output principalId string = func.identity.principalId
output defaultHostName string = func.properties.defaultHostName
