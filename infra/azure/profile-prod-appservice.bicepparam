// profile-prod-appservice.bicepparam — PROD (App Service) profile.
// Full production stack on App Service: backend + Functions workers +
// Service Bus queues + Cosmos DB chat history. No AKS, no ML workspace.
// Deploy with:
//   az deployment sub create --location eastus \
//     --template-file infra/azure/main.bicep \
//     --parameters infra/azure/profile-prod-appservice.bicepparam \
//     --parameters postgresAdminPassword="<from Key Vault>"
using './main.bicep'

param environmentName = 'prod'
param location = 'eastus'

param deployAppService = true
param deployFunctions = true
param deployAks = false
param deployMl = false
param deployEventDriven = true
param deployCosmos = true
param deployAzureSql = false

param appServiceSkuName = 'P1v3'
param appServiceSkuTier = 'PremiumV3'
param searchSku = 'standard'
param openAiSkuName = 'S0'
param postgresSkuName = 'Standard_D2s_v3'
param postgresSkuTier = 'GeneralPurpose'
