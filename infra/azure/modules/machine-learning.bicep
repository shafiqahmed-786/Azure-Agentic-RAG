// machine-learning.bicep — Azure Machine Learning workspace (ml profile only).
// System-assigned identity; the workspace is wired to the storage account,
// Key Vault and Application Insights supplied by the caller (their resource
// IDs — no keys). Public network access is off by default; the ml profile
// is expected to run behind the workspace firewall / private endpoints.
@description('Azure region.')
param location string

@description('ML workspace name.')
param workspaceName string

@description('Tags applied to the workspace.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('Resource ID of the storage account backing the workspace.')
param storageAccountId string

@description('Resource ID of the Key Vault backing the workspace.')
param keyVaultId string

@description('Resource ID of the Application Insights component backing the workspace.')
param appInsightsId string

@description('Public network access. Disabled = secure default for the ml profile.')
@allowed([
  'Enabled'
  'Disabled'
])
param publicNetworkAccess string = 'Disabled'

@description('Principal ID of an identity that may use the workspace. Empty = no assignment.')
param userPrincipalId string = ''

@description('Role definition ID to assign to userPrincipalId (full resource ID). Empty = no assignment. Suggested: AzureML Data Scientist — verify the GUID in your tenant.')
param userRoleDefinitionId string = ''

resource workspace 'Microsoft.MachineLearningServices/workspaces@2024-04-01' = {
  name: workspaceName
  location: location
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    storageAccount: storageAccountId
    keyVault: keyVaultId
    applicationInsights: appInsightsId
    publicNetworkAccess: publicNetworkAccess
  }
}

resource userAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(userPrincipalId) && !empty(userRoleDefinitionId)) {
  name: guid(workspace.id, userPrincipalId, userRoleDefinitionId)
  scope: workspace
  properties: {
    roleDefinitionId: userRoleDefinitionId
    principalId: userPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: workspace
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

output workspaceId string = workspace.id
output workspaceName string = workspace.name
output principalId string = workspace.identity.principalId
