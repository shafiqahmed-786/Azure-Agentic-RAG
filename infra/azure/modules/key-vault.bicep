// key-vault.bicep — Azure Key Vault (RBAC authorization, no access policies).
// Secrets are the single source of truth for app settings; nothing in this
// repo hardcodes a secret. Network default is Deny (Azure services bypass);
// open it only via a private endpoint or an explicit allow-list change.
@description('Azure region.')
param location string

@description('Key Vault name (globally unique, 3-24 chars, lowercase alphanumeric + hyphen).')
param vaultName string

@description('Azure AD tenant ID that owns the vault.')
param tenantId string = subscription().tenantId

@description('Tags applied to the vault.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('Principal ID (object ID) of the app identity that may read secrets. Empty = no assignment.')
param secretsReaderPrincipalId string = ''

@description('Network default action. Deny = secure default; set to Allow only for a dev sandbox.')
@allowed([
  'Deny'
  'Allow'
])
param networkDefaultAction string = 'Deny'

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: vaultName
  location: location
  tags: tags
  properties: {
    tenantId: tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
    enableSoftDelete: true
    enablePurgeProtection: true
    publicNetworkAccess: 'Enabled'
    networkAcls: {
      bypass: 'AzureServices'
      defaultAction: networkDefaultAction
    }
  }
}

// Key Vault Secrets User (4633458b-17de-408a-b874-0445c86b69e6) — read-only
// secret access for the app's managed identity. Least privilege: no write.
resource secretsUserAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(secretsReaderPrincipalId)) {
  name: guid(vault.id, secretsReaderPrincipalId, '4633458b-17de-408a-b874-0445c86b69e6')
  scope: vault
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '4633458b-17de-408a-b874-0445c86b69e6')
    principalId: secretsReaderPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: vault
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

output vaultId string = vault.id
output vaultName string = vault.name
output vaultUri string = vault.properties.vaultUri
