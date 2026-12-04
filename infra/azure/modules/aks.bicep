// aks.bicep — Azure Kubernetes Service cluster (optional; aks profile only).
// System-assigned control-plane identity + AAD-managed RBAC. The kubelet
// identity gets AcrPull on the registry supplied by the caller, so nodes pull
// images without registry credentials.
@description('Azure region.')
param location string

@description('AKS cluster name.')
param clusterName string

@description('DNS prefix for the cluster.')
param dnsPrefix string

@description('Tags applied to the cluster.')
param tags object = {}

@description('Resource ID of the Log Analytics workspace for diagnostics.')
param logAnalyticsWorkspaceId string

@description('Kubernetes version. Empty = latest supported default for the API version.')
param kubernetesVersion string = ''

@description('VM size for the system node pool.')
param nodeVmSize string = 'Standard_DS2_v2'

@description('Node count for the system node pool.')
@minValue(1)
@maxValue(10)
param nodeCount int = 2

@description('Resource ID of the container registry the kubelet identity may pull from. Empty = no AcrPull assignment.')
param containerRegistryId string = ''

@description('Container registry name (needed to scope the AcrPull assignment). Required when containerRegistryId is set.')
param containerRegistryName string = ''

resource aks 'Microsoft.ContainerService/managedClusters@2024-02-01' = {
  name: clusterName
  location: location
  tags: tags
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    dnsPrefix: dnsPrefix
    kubernetesVersion: empty(kubernetesVersion) ? null : kubernetesVersion
    enableRBAC: true
    aadProfile: {
      managed: true
      enableAzureRBAC: true
    }
    agentPoolProfiles: [
      {
        name: 'system'
        count: nodeCount
        vmSize: nodeVmSize
        osDiskSizeGB: 128
        osDiskType: 'Managed'
        mode: 'System'
        type: 'VirtualMachineScaleSets'
      }
    ]
    networkProfile: {
      networkPlugin: 'azure'
      networkPolicy: 'azure'
      loadBalancerSku: 'standard'
    }
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = if (!empty(containerRegistryId)) {
  name: containerRegistryName
}

// AcrPull (7f951dda-4ed3-4680-a7ca-43fe172d538d) for the kubelet identity.
resource acrPullAssignment 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(containerRegistryId)) {
  name: guid(acr.id, aks.properties.identityProfile.kubeletidentity.objectId, '7f951dda-4ed3-4680-a7ca-43fe172d538d')
  scope: acr
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')
    principalId: aks.properties.identityProfile.kubeletidentity.objectId
    principalType: 'ServicePrincipal'
  }
}

resource diagnostics 'Microsoft.Insights/diagnosticSettings@2021-05-01-preview' = {
  name: 'to-log-analytics'
  scope: aks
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

output clusterId string = aks.id
output clusterName string = aks.name
output principalId string = aks.identity.principalId
output kubeletPrincipalId string = aks.properties.identityProfile.kubeletidentity.objectId
