// storage.bicep — StorageV2 account for uploads / documents / backups.
// Secure defaults: TLS 1.2, no public blob access, shared-key auth OFF
// (Entra ID / managed identity only). If a legacy client still needs key
// auth, set allowSharedKeyAccess=true explicitly — do not weaken silently.
@description('Azure region.')
param location string

@description('Storage account name (globally unique, 3-24 lowercase alphanumeric).')
param storageAccountName string

@description('Tags applied to the account.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('Allow shared-key (account key) auth. False = Entra ID only (secure default).')
param allowSharedKeyAccess bool = false

@description('Blob container names to create.')
param containerNames array = [
  'uploads'
  'documents'
  'backups'
]

@description('Principal ID of the app identity that may read/write blobs. Empty = no assignment.')
param blobContributorPrincipalId string = ''

@description('Principal ID of the worker identity that may read blobs. Empty = no assignment.')
param blobReaderPrincipalId string = ''

resource storage 'Microsoft.Storage/storageAccounts@2023-01-01' = {
  name: storageAccountName
  location: location
  tags: tags
  sku: {
    name: 'Standard_LRS'
  }
  kind: 'StorageV2'
  properties: {
    minimumTlsVersion: 'TLS1_2'
    allowBlobPublicAccess: false
    allowSharedKeyAccess: allowSharedKeyAccess
    supportsHttpsTrafficOnly: true
    publicNetworkAccess: 'Enabled'
    encryption: {
      services: {
        blob: {
          enabled: true
        }
        file: {
          enabled: true
        }
      }
      keySource: 'Microsoft.Storage'
    }
  }
}

resource blobServices 'Microsoft.Storage/storageAccounts/blobServices@2023-01-01' = {
  parent: storage
  name: 'default'
  properties: {
    deleteRetentionPolicy: {
      enabled: true
      days: 7
    }
  }
}

resource containers 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = [for containerName in containerNames: {
  parent: blobServices
  name: containerName
  properties: {
    publicAccess: 'None'
  }
}]

// Storage Blob Data Contributor (ba92f5b4-2d11-453d-a403-e96b0029c9fe)
resource contributorAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(blobContributorPrincipalId)) {
  name: guid(storage.id, blobContributorPrincipalId, 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
  scope: storage
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'ba92f5b4-2d11-453d-a403-e96b0029c9fe')
    principalId: blobContributorPrincipalId
    principalType: 'ServicePrincipal'
  }
}

// Storage Blob Data Reader (2a2b9908-6ea1-4ae2-8e65-a410df84e7d1)
resource readerAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(blobReaderPrincipalId)) {
  name: guid(storage.id, blobReaderPrincipalId, '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1')
  scope: storage
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '2a2b9908-6ea1-4ae2-8e65-a410df84e7d1')
    principalId: blobReaderPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: storage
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

output storageAccountId string = storage.id
output storageAccountName string = storage.name
output blobEndpoint string = storage.properties.primaryEndpoints.blob
