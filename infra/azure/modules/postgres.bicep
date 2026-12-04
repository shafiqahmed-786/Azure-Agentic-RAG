// postgres.bicep — PostgreSQL Flexible Server (pgvector) + database.
// This is the platform backend's primary database (pgvector). The admin
// password is a @secure() parameter with NO default: pass it from the
// pipeline via a Key Vault variable group, never in a file. Public network
// access is on with a deny-all firewall except the Azure-services rule
// (opt-in); prefer a private endpoint for production.
@description('Azure region.')
param location string

@description('Flexible server name (globally unique, lowercase).')
param serverName string

@description('Database name.')
param databaseName string = 'ragstudio'

@description('Tags applied to the server.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('Administrator login name.')
param administratorLogin string = 'ragadmin'

@description('Administrator password. No default — supply via Key Vault / secure pipeline variable.')
@secure()
param administratorLoginPassword string

@description('SKU name. B_Standard_B1ms = cheapest burstable dev tier.')
param skuName string = 'Standard_B1ms'

@description('SKU tier.')
param skuTier string = 'Burstable'

@description('PostgreSQL major version.')
param postgresVersion string = '16'

@description('Storage size in GB.')
@minValue(32)
@maxValue(32768)
param storageSizeGb int = 32

@description('Backup retention in days.')
@minValue(7)
@maxValue(35)
param backupRetentionDays int = 7

@description('Allow Azure services (0.0.0.0 firewall rule). False = no inbound firewall rules at all.')
param allowAzureServices bool = false

resource server 'Microsoft.DBforPostgreSQL/flexibleServers@2023-12-01-preview' = {
  name: serverName
  location: location
  tags: tags
  sku: {
    name: skuName
    tier: skuTier
  }
  properties: {
    version: postgresVersion
    administratorLogin: administratorLogin
    administratorLoginPassword: administratorLoginPassword
    storage: {
      storageSizeGB: storageSizeGb
    }
    backup: {
      backupRetentionDays: backupRetentionDays
      geoRedundantBackup: 'Disabled'
    }
    highAvailability: {
      mode: 'Disabled'
    }
    network: {
      publicNetworkAccess: 'Enabled'
    }
    authConfig: {
      activeDirectoryAuth: 'Enabled'
      passwordAuth: 'Enabled'
    }
  }
}

resource database 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2023-12-01-preview' = {
  parent: server
  name: databaseName
  properties: {
    charset: 'UTF8'
    collation: 'en_US.utf8'
  }
}

// 0.0.0.0 = "allow Azure services" (Azure-internal traffic only).
resource azureServicesRule 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2023-12-01-preview' = if (allowAzureServices) {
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
