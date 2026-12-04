// azure-sql.bicep — Azure SQL logical server + database (optional; legacy
// parity with the upstream sample, which used SQL Server for the SQL agent).
// The admin password is a @secure() parameter with NO default: pass it from
// the pipeline via a Key Vault variable group, never in a file.
@description('Azure region.')
param location string

@description('SQL logical server name (globally unique, lowercase).')
param serverName string

@description('Database name.')
param databaseName string = 'ragstudio'

@description('Tags applied to the server.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('Administrator login name.')
param administratorLogin string = 'sqladmin'

@description('Administrator password. No default — supply via Key Vault / secure pipeline variable.')
@secure()
param administratorLoginPassword string

@description('Database SKU name.')
param skuName string = 'Basic'

@description('Database SKU tier.')
param skuTier string = 'Basic'

@description('Allow Azure services (0.0.0.0 firewall rule). False = no inbound firewall rules at all.')
param allowAzureServices bool = false

resource server 'Microsoft.Sql/servers@2023-08-01-preview' = {
  name: serverName
  location: location
  tags: tags
  properties: {
    administratorLogin: administratorLogin
    administratorLoginPassword: administratorLoginPassword
    minimalTlsVersion: '1.2'
    publicNetworkAccess: 'Enabled'
  }
}

resource database 'Microsoft.Sql/servers/databases@2023-08-01-preview' = {
  parent: server
  name: databaseName
  location: location
  tags: tags
  sku: {
    name: skuName
    tier: skuTier
  }
  properties: {
    collation: 'SQL_Latin1_General_CP1_CI_AS'
  }
}

// 0.0.0.0 = "allow Azure services" (Azure-internal traffic only).
resource azureServicesRule 'Microsoft.Sql/servers/firewallRules@2023-08-01-preview' = if (allowAzureServices) {
  parent: server
  name: 'AllowAzureServices'
  properties: {
    startIpAddress: '0.0.0.0'
    endIpAddress: '0.0.0.0'
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: server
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

output serverId string = server.id
output serverName string = server.name
output fullyQualifiedDomainName string = server.properties.fullyQualifiedDomainName
output databaseName string = database.name
