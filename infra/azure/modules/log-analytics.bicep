// log-analytics.bicep — Log Analytics workspace (diagnostics sink for all modules).
// No managed identity: a workspace has no identity. No diagnostics on itself.
@description('Azure region for the workspace.')
param location string

@description('Workspace name (globally unique within the resource group scope is not required; keep it short).')
param workspaceName string

@description('Tags applied to the workspace.')
param tags object = {}

@description('Daily cap in GB. -1 means no cap (default).')
param dailyQuotaGb int = -1

@description('Retention in days (30-730).')
@minValue(30)
@maxValue(730)
param retentionInDays int = 30

resource workspace 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: workspaceName
  location: location
  tags: tags
  properties: {
    sku: {
      name: 'PerGB2018'
    }
    retentionInDays: retentionInDays
    workspaceCapping: {
      dailyQuotaGb: dailyQuotaGb
    }
    publicNetworkAccessForIngestion: 'Enabled'
    publicNetworkAccessForQuery: 'Enabled'
  }
}

output workspaceId string = workspace.id
output workspaceName string = workspace.name
output customerId string = workspace.properties.customerId
