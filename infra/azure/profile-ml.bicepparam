// profile-ml.bicepparam — ML profile.
// Adds the Azure ML workspace (public network access disabled) on top of the
// App Service backend, for notebook / training workloads against the same
// storage account, Key Vault and Application Insights.
// Deploy with:
//   az deployment sub create --location eastus \
//     --template-file infra/azure/main.bicep \
//     --parameters infra/azure/profile-ml.bicepparam \
//     --parameters postgresAdminPassword="<from Key Vault>"
using './main.bicep'

param environmentName = 'ml'
param location = 'eastus'

param deployAppService = true
param deployFunctions = false
param deployAks = false
param deployMl = true
param deployEventDriven = false
param deployCosmos = false
param deployAzureSql = false

param appServiceSkuName = 'B1'
param appServiceSkuTier = 'Basic'
param searchSku = 'basic'
param openAiSkuName = 'S0'
param postgresSkuName = 'Standard_B1ms'
param postgresSkuTier = 'Burstable'
