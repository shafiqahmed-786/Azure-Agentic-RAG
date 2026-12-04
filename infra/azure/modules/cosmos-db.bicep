// cosmos-db.bicep — Cosmos DB (NoSQL) account + database + containers.
// Optional; used by the upstream checkpointer and the event-driven profile
// for chat history / agent runs. disableLocalAuth defaults to true (Entra ID
// only — no account keys usable); data access is via the built-in Cosmos DB
// Data Contributor role on the app identity, scoped to the database.
@description('Azure region.')
param location string

@description('Cosmos DB account name (globally unique, lowercase).')
param accountName string

@description('Tags applied to the account.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('Database name.')
param databaseName string = 'ragstudio'

@description('Container names to create (partition key /id).')
param containerNames array = [
  'chat_history'
  'agent_runs'
]

@description('Disable local (key) auth. True = Entra ID only (secure default).')
param disableLocalAuth bool = true

@description('Principal ID of the app identity that may read/write Cosmos data. Empty = no assignment.')
param dataContributorPrincipalId string = ''

resource account 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' = {
  name: accountName
  location: location
  tags: tags
  kind: 'GlobalDocumentDB'
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    databaseAccountOfferType: 'Standard'
    consistencyPolicy: {
      defaultConsistencyLevel: 'Session'
    }
    locations: [
      {
        locationName: location
        failoverPriority: 0
        isZoneRedundant: false
      }
    ]
    disableLocalAuth: disableLocalAuth
    publicNetworkAccess: 'Enabled'
  }
}

resource database 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2024-05-15' = {
  parent: account
  name: databaseName
  properties: {
    resource: {
      id: databaseName
    }
    options: {
      throughput: 400
    }
  }
}

resource containers 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2024-05-15' = [for containerName in containerNames: {
  parent: database
  name: containerName
  properties: {
    resource: {
      id: containerName
      partitionKey: {
        paths: [
          '/id'
        ]
        kind: 'Hash'
      }
    }
  }
}]

// Cosmos DB Built-in Data Contributor (00000000-0000-0000-0000-000000000002),
// scoped to the database (not the whole account).
resource dataContributorAssignment 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2024-05-15' = if (!empty(dataContributorPrincipalId)) {
  parent: account
  name: guid(account.id, database.id, dataContributorPrincipalId, '00000000-0000-0000-0000-000000000002')
  properties: {
    roleDefinitionId: '${account.id}/sqlRoleDefinitions/00000000-0000-0000-0000-000000000002'
    principalId: dataContributorPrincipalId
    scope: database.id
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
output documentEndpoint string = account.properties.documentEndpoint
output databaseName string = database.name
output principalId string = account.identity.principalId
