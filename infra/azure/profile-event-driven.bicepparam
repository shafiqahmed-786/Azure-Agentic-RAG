// profile-event-driven.bicepparam — EVENT-DRIVEN profile.
// App Service + Functions + Service Bus, without Cosmos or AKS. Ingestion
// runs as Functions triggered from the Service Bus queues; the RQ worker in
// docker-compose is replaced by queue-triggered Functions.
// Deploy with:
//   az deployment sub create --location eastus \
//     --template-file infra/azure/main.bicep \
//     --parameters infra/azure/profile-event-driven.bicepparam \
//     --parameters postgresAdminPassword="<from Key Vault>"
using './main.bicep'

param environmentName = 'events'
param location = 'eastus'

param deployAppService = true
param deployFunctions = true
param deployAks = false
param deployMl = false
param deployEventDriven = true
param deployCosmos = false
param deployAzureSql = false

param appServiceSkuName = 'P1v3'
param appServiceSkuTier = 'PremiumV3'
param searchSku = 'standard'
param openAiSkuName = 'S0'
param postgresSkuName = 'Standard_D2s_v3'
param postgresSkuTier = 'GeneralPurpose'
