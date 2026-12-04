// ai-search.bicep — Azure AI Search (retrieval index host).
// System-assigned identity; the app reads/writes indexes with the RBAC roles
// below, not the admin key. disableLocalAuth defaults to false because the
// current backend reads AZURE_SEARCH_KEY; flip it to true once the backend
// authenticates with DefaultAzureCredential, then delete the admin key.
@description('Azure region.')
param location string

@description('Search service name (globally unique, lowercase).')
param searchServiceName string

@description('Tags applied to the service.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('SKU. basic = dev; standard = prod (scaling, more indexes).')
@allowed([
  'basic'
  'standard'
  'standard2'
  'standard3'
  'storage_optimized_l1'
  'storage_optimized_l2'
])
param sku string = 'basic'

@description('Replica count.')
@minValue(1)
@maxValue(12)
param replicaCount int = 1

@description('Partition count.')
@minValue(1)
@maxValue(12)
param partitionCount int = 1

@description('Disable local (key) auth. True = Entra ID only.')
param disableLocalAuth bool = false

@description('Principal ID of the app identity that may read/write search indexes. Empty = no assignment.')
param indexContributorPrincipalId string = ''

@description('Principal ID of an identity that may only read search indexes. Empty = no assignment.')
param indexReaderPrincipalId string = ''

resource search 'Microsoft.Search/searchServices@2023-11-01' = {
  name: searchServiceName
  location: location
  tags: tags
  sku: {
    name: sku
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    replicaCount: replicaCount
    partitionCount: partitionCount
    hostingMode: 'default'
    publicNetworkAccess: 'enabled'
    disableLocalAuth: disableLocalAuth
    authOptions: {
      aadOrApiKey: {
        aadAuthFailureMode: 'http401WithBearerChallenge'
      }
    }
  }
}

// Search Index Data Contributor (8ebe5a00-799e-43f5-93ac-243d3dce5fc7)
resource contributorAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(indexContributorPrincipalId)) {
  name: guid(search.id, indexContributorPrincipalId, '8ebe5a00-799e-43f5-93ac-243d3dce5fc7')
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '8ebe5a00-799e-43f5-93ac-243d3dce5fc7')
    principalId: indexContributorPrincipalId
    principalType: 'ServicePrincipal'
  }
}

// Search Index Data Reader (1407120a-92aa-4202-b7e9-c0e197c71c8f)
resource readerAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(indexReaderPrincipalId)) {
  name: guid(search.id, indexReaderPrincipalId, '1407120a-92aa-4202-b7e9-c0e197c71c8f')
  scope: search
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '1407120a-92aa-4202-b7e9-c0e197c71c8f')
    principalId: indexReaderPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: search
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

output searchServiceId string = search.id
output searchServiceName string = search.name
output endpoint string = 'https://${search.name}.search.windows.net'
output principalId string = search.identity.principalId
