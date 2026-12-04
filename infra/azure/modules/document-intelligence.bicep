// document-intelligence.bicep — Azure AI Document Intelligence (Form Recognizer).
// System-assigned identity. The caller-supplied role (default: none) is how
// the app identity gets access: pass the "Cognitive Services User" role
// definition ID explicitly, because that role's GUID is not pinned in this
// template — verify it against your tenant before relying on it.
@description('Azure region.')
param location string

@description('Document Intelligence account name (globally unique, lowercase).')
param accountName string

@description('Custom subdomain name (required; used in the endpoint URL).')
param customSubDomainName string

@description('Tags applied to the account.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('SKU. S0 is the standard pay-as-you-go tier.')
param skuName string = 'S0'

@description('Disable local (key) auth. True = Entra ID only.')
param disableLocalAuth bool = false

@description('Principal ID of the app identity that may call Document Intelligence. Empty = no assignment.')
param callerPrincipalId string = ''

@description('Role definition ID to assign to callerPrincipalId (full resource ID). Empty = no assignment. Suggested: Cognitive Services User — verify the GUID in your tenant.')
param callerRoleDefinitionId string = ''

resource account 'Microsoft.CognitiveServices/accounts@2023-10-01-preview' = {
  name: accountName
  location: location
  tags: tags
  kind: 'FormRecognizer'
  sku: {
    name: skuName
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    customSubDomainName: customSubDomainName
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: disableLocalAuth
  }
}

resource callerAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(callerPrincipalId) && !empty(callerRoleDefinitionId)) {
  name: guid(account.id, callerPrincipalId, callerRoleDefinitionId)
  scope: account
  properties: {
    roleDefinitionId: callerRoleDefinitionId
    principalId: callerPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: account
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

output accountId string = account.id
output accountName string = account.name
output endpoint string = account.properties.endpoint
output principalId string = account.identity.principalId
