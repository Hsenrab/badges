targetScope = 'resourceGroup'

@description('Globally unique web app name; also the PostgreSQL Entra principal name.')
param appName string
param location string = 'swedencentral'
@description('Resource ID of the existing shared Linux App Service plan, in the same region.')
param planResourceId string
param postgresHost string
param databaseName string
param applicationInsightsConnectionString string
@secure()
@minLength(32)
@description('Django signing key supplied from Azure, never stored in source or GitHub.')
param djangoSecretKey string

resource webApp 'Microsoft.Web/sites@2023-12-01' = {
  name: appName
  location: location
  kind: 'app,linux'
  identity: {
    type: 'SystemAssigned'
  }
  tags: {
    app: appName
  }
  properties: {
    serverFarmId: planResourceId
    httpsOnly: true
    siteConfig: {
      alwaysOn: true
      linuxFxVersion: 'PYTHON|3.13'
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      appCommandLine: 'python manage.py migrate --noinput && gunicorn config.wsgi:application --bind=0.0.0.0:8000'
      appSettings: [
        {
          name: 'POSTGRES_HOST'
          value: postgresHost
        }
        {
          name: 'POSTGRES_DB'
          value: databaseName
        }
        {
          name: 'POSTGRES_USER'
          value: appName
        }
        {
          name: 'DJANGO_SETTINGS_MODULE'
          value: 'config.settings'
        }
        {
          name: 'DJANGO_SECRET_KEY'
          value: djangoSecretKey
        }
        {
          name: 'APPLICATIONINSIGHTS_CONNECTION_STRING'
          value: applicationInsightsConnectionString
        }
        {
          name: 'SCM_DO_BUILD_DURING_DEPLOYMENT'
          value: 'true'
        }
        {
          name: 'DISABLE_COLLECTSTATIC'
          value: 'true'
        }
      ]
    }
  }
}

output webAppName string = webApp.name
output webAppUrl string = 'https://${webApp.properties.defaultHostName}'
output managedIdentityPrincipalId string = webApp.identity.principalId
output possibleOutboundIpAddresses string = webApp.properties.possibleOutboundIpAddresses
