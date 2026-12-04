// azure-openai.bicep — Azure OpenAI account + chat/embedding deployments.
// System-assigned identity; the app calls models with the Cognitive Services
// OpenAI User role, not the account key. disableLocalAuth defaults to false
// because the current backend reads AZURE_OPENAI_API_KEY; flip it to true
// once the backend authenticates with DefaultAzureCredential.
@description('Azure region. Must be a region where the chosen models are available.')
param location string

@description('Azure OpenAI account name (globally unique, lowercase).')
param accountName string

@description('Custom subdomain name (required; used in the endpoint URL).')
param customSubDomainName string

@description('Tags applied to the account.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('SKU. S0 is the standard pay-as-you-go tier.')
param skuName string = 'S0'

@description('Chat deployment name (also the deployment id the app calls).')
param chatDeploymentName string = 'gpt-4o'

@description('Chat model name.')
param chatModelName string = 'gpt-4o'

@description('Chat model version.')
param chatModelVersion string = '2024-08-06'

@description('Chat deployment throughput (tokens per minute, thousands).')
param chatCapacity int = 10

@description('Embedding deployment name.')
param embeddingDeploymentName string = 'text-embedding-3-small'

@description('Embedding model name.')
param embeddingModelName string = 'text-embedding-3-small'

@description('Embedding model version.')
param embeddingModelVersion string = '1'

@description('Embedding deployment throughput (tokens per minute, thousands).')
param embeddingCapacity int = 10

@description('Disable local (key) auth. True = Entra ID only.')
param disableLocalAuth bool = false

@description('Principal ID of the app identity that may call OpenAI models. Empty = no assignment.')
param openAiUserPrincipalId string = ''

resource account 'Microsoft.CognitiveServices/accounts@2023-10-01-preview' = {
  name: accountName
  location: location
  tags: tags
  kind: 'OpenAI'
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

resource chatDeployment 'Microsoft.CognitiveServices/accounts/deployments@2023-10-01-preview' = {
  parent: account
  name: chatDeploymentName
  sku: {
    name: 'Standard'
    capacity: chatCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: chatModelName
      version: chatModelVersion
    }
  }
}

resource embeddingDeployment 'Microsoft.CognitiveServices/accounts/deployments@2023-10-01-preview' = {
  parent: account
  name: embeddingDeploymentName
  sku: {
    name: 'Standard'
    capacity: embeddingCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: embeddingModelName
      version: embeddingModelVersion
    }
  }
}

// Cognitive Services OpenAI User (a001fd3d-188f-4b5d-8217-442878e5d3e7)
resource openAiUserAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(openAiUserPrincipalId)) {
  name: guid(account.id, openAiUserPrincipalId, 'a001fd3d-188f-4b5d-8217-442878e5d3e7')
  scope: account
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', 'a001fd3d-188f-4b5d-8217-442878e5d3e7')
    principalId: openAiUserPrincipalId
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
output chatDeploymentName string = chatDeployment.name
output embeddingDeploymentName string = embeddingDeployment.name
output principalId string = account.identity.principalId
