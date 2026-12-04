// profile-aks.bicepparam — AKS profile.
// Kubernetes-hosted backend/frontend: AKS cluster + Container Registry +
// Functions for ingestion. App Service is off; the backend runs as a
// container in the cluster (see .azure-pipelines/templates/aks-deploy.yml).
// Deploy with:
//   az deployment sub create --location eastus \
//     --template-file infra/azure/main.bicep \
//     --parameters infra/azure/profile-aks.bicepparam \
//     --parameters postgresAdminPassword="<from Key Vault>"
using './main.bicep'

param environmentName = 'aks'
param location = 'eastus'

param deployAppService = false
param deployFunctions = true
param deployAks = true
param deployMl = false
param deployEventDriven = false
param deployCosmos = false
param deployAzureSql = false

param searchSku = 'standard'
param openAiSkuName = 'S0'
param postgresSkuName = 'Standard_D2s_v3'
param postgresSkuTier = 'GeneralPurpose'
