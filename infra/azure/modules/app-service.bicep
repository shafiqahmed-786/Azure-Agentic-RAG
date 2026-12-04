// app-service.bicep — App Service Plan + Linux Web App (FastAPI backend).
// System-assigned managed identity by default; pass userAssignedIdentityId
// to add a user-assigned identity as well. Secrets reach the app only as
// Key Vault references (@Microsoft.KeyVault(...)) supplied via appSettings —
// never as literal values in this template or in pipeline YAML.
@description('Azure region.')
param location string

@description('App Service Plan name.')
param planName string

@description('Web App name (globally unique; becomes <name>.azurewebsites.net).')
param appName string

@description('Tags applied to both resources.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('App Service Plan SKU. B1 = cheapest usable dev tier; P1v3 = prod default.')
param skuName string = 'B1'

@description('App Service Plan tier matching skuName.')
param skuTier string = 'Basic'

@description('Python runtime for the backend. Must match platform/backend (3.12).')
param linuxFxVersion string = 'PYTHON|3.12'

@description('App settings as name/value pairs. Use Key Vault references for secrets.')
param appSettings array = []

@description('Resource ID of a user-assigned managed identity to attach as well. Empty = system-assigned only.')
param userAssignedIdentityId string = ''

@description('Key Vault name the app identity needs Secrets User on. Empty = no vault assignment here (key-vault module handles it).')
param keyVaultName string = ''

resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: planName
  location: location
  tags: tags
  kind: 'linux'
  sku: {
    name: skuName
    tier: skuTier
  }
  properties: {
    reserved: true
  }
}

resource app 'Microsoft.Web/sites@2023-12-01' = {
  name: appName
  location: location
  tags: tags
  kind: 'app,linux'
  identity: {
    type: empty(userAssignedIdentityId) ? 'SystemAssigned' : 'SystemAssigned,UserAssigned'
    userAssignedIdentities: empty(userAssignedIdentityId) ? null : {
      '${userAssignedIdentityId}': {}
    }
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    siteConfig: {
      linuxFxVersion: linuxFxVersion
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appSettings: appSettings
      healthCheckPath: '/health'
    }
  }
}

resource kv 'Microsoft.KeyVault/vaults@2023-07-01' existing = if (!empty(keyVaultName)) {
  name: keyVaultName
}

// Key Vault Secrets User (4633458b-17de-408a-b874-0445c86b69e6) for the app identity.
resource secretsUserAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(keyVaultName)) {
  name: guid(kv.id, app.identity.principalId, '4633458b-17de-408a-b874-0445c86b69e6')
  scope: kv
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')
    principalId: app.identity.principalId
    principalType: 'ServicePrincipal'
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: app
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

output appId string = app.id
output appName string = app.name
output principalId string = app.identity.principalId
output defaultHostName string = app.properties.defaultHostName
output planId string = plan.id
