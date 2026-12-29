param(
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-z][a-z0-9-]{0,28}[a-z0-9]$', Options = 'None')]
    [string] $App,
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$', Options = 'None')]
    [string] $Repo,
    [Parameter(Mandatory = $true)]
    [ValidatePattern('^[a-z][a-z0-9-]{0,28}[a-z0-9]$', Options = 'None')]
    [string] $SharedPrefix,
    [switch] $Apply
)

$ErrorActionPreference = 'Stop'
$group = "$App-rg"
$sharedGroup = "$SharedPrefix-shared-rg"
if ($group -ieq $sharedGroup) { throw 'The app resource group must differ from the shared resource group.' }
$identity = "$App-id"
$appRegistration = "$App-github-deploy"
$registrationMarker = "app-starter setup-azure: $Repo"
$subject = "repo:$($Repo):environment:production"
$environmentApi = "repos/$Repo/environments/production"

if (-not $Apply) {
    Write-Host "Dry run: prepare $group and $identity using shared resources in $sharedGroup."
    Write-Host "Dry run: configure $appRegistration to trust only $subject and assign deploy roles."
    Write-Host "Dry run: configure $Repo production variables and allow only v* tags, removing other deployment policies."
    Write-Host 'Use -Apply to make changes. Next: Deploy 10 database setup, then create the first release tag.'
    return
}

foreach ($command in @('az', 'gh')) {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) {
        throw "$command is required."
    }
}

function Read-Az {
    param([string[]] $Arguments)
    $result = & az @Arguments --output json
    if ($LASTEXITCODE -ne 0) { throw "Azure command failed: $($Arguments -join ' ')" }
    return (($result -join "`n") | ConvertFrom-Json)
}

function Write-Az {
    param([string[]] $Arguments)
    & az @Arguments --output none
    if ($LASTEXITCODE -ne 0) { throw "Azure command failed: $($Arguments -join ' ')" }
}

function Read-Gh {
    param([string[]] $Arguments)
    $result = & gh api @Arguments
    if ($LASTEXITCODE -ne 0) { throw "GitHub API command failed: $($Arguments -join ' ')" }
    return (($result -join "`n") | ConvertFrom-Json)
}

function Write-Gh {
    param([string] $Method, [string] $Endpoint, [object] $Body)
    if ($null -eq $Body) {
        & gh api --method $Method $Endpoint --silent
    } else {
        $file = [System.IO.Path]::GetTempFileName()
        try {
            [System.IO.File]::WriteAllText($file, ($Body | ConvertTo-Json -Depth 20 -Compress), (New-Object System.Text.UTF8Encoding $false))
            & gh api --method $Method $Endpoint --input $file --silent
        } finally {
            Remove-Item -LiteralPath $file -Force
        }
    }
    if ($LASTEXITCODE -ne 0) { throw "GitHub API $Method $Endpoint failed." }
}

$account = Read-Az @('account', 'show')
if (-not $account.id -or -not $account.tenantId) { throw 'Select an Azure subscription with az login and az account set.' }
Write-Host "Azure subscription: $($account.name) ($($account.id)), tenant $($account.tenantId); GitHub repository: $Repo."
if ((Read-Host 'Continue with this subscription and repository? Type yes') -cne 'yes') { throw 'Setup cancelled.' }
$repository = Read-Gh @("repos/$Repo")
if ($repository.full_name -cne $Repo) { throw "Use the repository's exact GitHub name: $($repository.full_name)." }
$plans = @(Read-Az @('appservice', 'plan', 'list', '--resource-group', $sharedGroup))
$plan = @($plans | Where-Object { $_.name -ceq "$SharedPrefix-plan" })
if ($plan.Count -ne 1 -or -not $plan[0].id -or -not $plan[0].location) { throw 'Expected exactly one shared App Service plan.' }
$servers = @(Read-Az @('postgres', 'flexible-server', 'list', '--resource-group', $sharedGroup))
$server = @($servers | Where-Object { $_.name -clike "$SharedPrefix-pg-*" })
if ($server.Count -ne 1 -or -not $server[0].fullyQualifiedDomainName) { throw 'Expected exactly one shared PostgreSQL server.' }
$insights = Read-Az @('monitor', 'app-insights', 'component', 'show', '--resource-group', $sharedGroup, '--app', "$SharedPrefix-insights")
if (-not $insights.connectionString) { throw 'Shared Application Insights connection string is missing.' }
$groupId = "/subscriptions/$($account.id)/resourceGroups/$group"
$planRole = "$SharedPrefix-plan-join"
$sharedGroupId = "/subscriptions/$($account.id)/resourceGroups/$sharedGroup"
$definitions = @(Read-Az @('role', 'definition', 'list', '--name', $planRole, '--scope', $sharedGroupId))
if ($definitions.Count -gt 1) { throw "More than one role is named $planRole." }

$apps = @(Read-Az @('ad', 'app', 'list', '--display-name', $appRegistration))
$apps = @($apps | Where-Object { $_.displayName -ceq $appRegistration })
if ($apps.Count -gt 1) { throw "More than one application is named $appRegistration; resolve this before continuing." }
if ($apps.Count -eq 1) {
    $registration = Read-Az @('ad', 'app', 'show', '--id', $apps[0].appId)
    if ($registration.notes -cne $registrationMarker) {
        throw "$appRegistration was not created by this setup for $Repo; delete it or choose another name."
    }
    if (@($registration.passwordCredentials | Where-Object { $null -ne $_ }).Count -gt 0 -or
        @($registration.keyCredentials | Where-Object { $null -ne $_ }).Count -gt 0) {
        throw "$appRegistration has stored credentials; remove them before continuing."
    }
    $credentials = @(Read-Az @('ad', 'app', 'federated-credential', 'list', '--id', $registration.appId))
    if (@($credentials | Where-Object {
        $_.issuer -cne 'https://token.actions.githubusercontent.com' -or
        $_.subject -cne $subject -or @($_.audiences).Count -ne 1 -or
        $_.audiences[0] -cne 'api://AzureADTokenExchange'
    }).Count -gt 0 -or $credentials.Count -gt 1) {
        throw "$appRegistration has other federated credentials; remove them before continuing."
    }
    $existingPrincipals = @(Read-Az @('ad', 'sp', 'list', '--filter', "appId eq '$($registration.appId)'"))
    if ($existingPrincipals.Count -gt 1) { throw 'More than one service principal exists for the app registration.' }
    if ($existingPrincipals.Count -eq 1) {
        $existingPrincipal = Read-Az @('ad', 'sp', 'show', '--id', $existingPrincipals[0].id)
        if (-not $existingPrincipal.id) { throw 'The deploy service principal has no object ID.' }
        if (@($existingPrincipal.passwordCredentials | Where-Object { $null -ne $_ }).Count -gt 0 -or
            @($existingPrincipal.keyCredentials | Where-Object { $null -ne $_ }).Count -gt 0) {
            throw 'The deploy service principal has stored credentials; remove them before continuing.'
        }
    }
}

$pages = @(Read-Gh @("repos/$Repo/environments?per_page=100", '--paginate', '--slurp'))
$environments = @($pages | ForEach-Object { $_.environments })
$production = @($environments | Where-Object { $_.name -ieq 'production' })
if ($production.Count -gt 1) { throw 'More than one production environment exists.' }

if ($production.Count -eq 0 -or $production[0].deployment_branch_policy.protected_branches -ne $false -or $production[0].deployment_branch_policy.custom_branch_policies -ne $true) {
    Write-Gh 'PUT' $environmentApi @{ deployment_branch_policy = @{ protected_branches = $false; custom_branch_policies = $true } }
    Write-Host 'Configured production environment for custom deployment policies.'
}
$policyPages = @(Read-Gh @("$environmentApi/deployment-branch-policies?per_page=100", '--paginate', '--slurp'))
$policies = @($policyPages | ForEach-Object { $_.branch_policies } | Where-Object { $null -ne $_ })
$tagPolicies = @($policies | Where-Object { $_.name -ceq 'v*' -and $_.type -ceq 'tag' })
if ($tagPolicies.Count -eq 0) {
    Write-Gh 'POST' "$environmentApi/deployment-branch-policies" @{ name = 'v*'; type = 'tag' }
    Write-Host 'Allowed v* tags in production.'
}
foreach ($policy in $policies) {
    if ($policy.name -cne 'v*' -or $policy.type -cne 'tag') {
        Write-Gh 'DELETE' "$environmentApi/deployment-branch-policies/$($policy.id)" $null
        Write-Host "Removed production policy $($policy.name) ($($policy.type))."
    }
}

$groups = @(Read-Az @('group', 'list'))
$existingGroup = @($groups | Where-Object { $_.name -ieq $group })
if ($existingGroup.Count -eq 0) {
    Write-Az @('group', 'create', '--name', $group, '--location', $plan[0].location, '--tags', "app=$App")
    Write-Host "Created resource group $group."
} else {
    if (($existingGroup[0].location -replace '\s', '') -ine ($plan[0].location -replace '\s', '')) { throw "$group is not in the shared plan's region." }
    if ($existingGroup[0].tags.app -cne $App) {
        Write-Az @('tag', 'update', '--resource-id', $existingGroup[0].id, '--operation', 'merge', '--tags', "app=$App")
        Write-Host "Tagged resource group $group."
    }
}
$identities = @(Read-Az @('identity', 'list', '--resource-group', $group))
if (@($identities | Where-Object { $_.name -ieq $identity }).Count -eq 0) {
    Write-Az @('identity', 'create', '--resource-group', $group, '--name', $identity)
    Write-Host "Created managed identity $identity."
}

if ($apps.Count -eq 0) {
    $file = [System.IO.Path]::GetTempFileName()
    try {
        $body = @{ displayName = $appRegistration; signInAudience = 'AzureADMyOrg'; notes = $registrationMarker }
        [System.IO.File]::WriteAllText($file, ($body | ConvertTo-Json -Compress), (New-Object System.Text.UTF8Encoding $false))
        $registration = Read-Az @('rest', '--method', 'post', '--url', 'https://graph.microsoft.com/v1.0/applications', '--body', "@$file")
    } finally {
        Remove-Item -LiteralPath $file -Force
    }
    $credentials = @()
    Write-Host "Created app registration $appRegistration."
}
if ($credentials.Count -eq 0) {
    $file = [System.IO.Path]::GetTempFileName()
    try {
        $credential = @{
            name = 'github-production'
            issuer = 'https://token.actions.githubusercontent.com'
            subject = $subject
            audiences = @('api://AzureADTokenExchange')
        }
        [System.IO.File]::WriteAllText($file, ($credential | ConvertTo-Json -Compress), (New-Object System.Text.UTF8Encoding $false))
        Write-Az @('ad', 'app', 'federated-credential', 'create', '--id', $registration.appId, '--parameters', $file)
    } finally {
        Remove-Item -LiteralPath $file -Force
    }
    Write-Host 'Created production-only federated credential.'
}
$principals = @(Read-Az @('ad', 'sp', 'list', '--filter', "appId eq '$($registration.appId)'"))
if ($principals.Count -gt 1) { throw 'More than one service principal exists for the app registration.' }
if ($principals.Count -eq 0) {
    $principal = Read-Az @('ad', 'sp', 'create', '--id', $registration.appId)
    Write-Host 'Created deploy service principal.'
} else {
    $principal = $principals[0]
}
if (-not $principal.id) { throw 'The deploy service principal has no object ID.' }
if ($definitions.Count -eq 0) {
    $file = [System.IO.Path]::GetTempFileName()
    try {
        $roleDefinition = @{
            Name = $planRole
            IsCustom = $true
            Description = 'Allow an app deployment to use the shared App Service plan.'
            Actions = @('Microsoft.Web/serverfarms/read', 'Microsoft.Web/serverfarms/join/action')
            NotActions = @()
            DataActions = @()
            NotDataActions = @()
            AssignableScopes = @($sharedGroupId)
        }
        [System.IO.File]::WriteAllText($file, ($roleDefinition | ConvertTo-Json -Depth 10 -Compress), (New-Object System.Text.UTF8Encoding $false))
        Write-Az @('role', 'definition', 'create', '--role-definition', $file)
    } finally {
        Remove-Item -LiteralPath $file -Force
    }
    Write-Host "Created plan-join role $planRole."
}
foreach ($assignment in @(
    @{ role = 'Contributor'; scope = $groupId },
    @{ role = $planRole; scope = $plan[0].id }
)) {
    $roles = @(Read-Az @('role', 'assignment', 'list', '--assignee-object-id', $principal.id, '--scope', $assignment.scope))
    if (@($roles | Where-Object { $_.roleDefinitionName -eq $assignment.role -and $_.scope -ieq $assignment.scope }).Count -eq 0) {
        Write-Az @('role', 'assignment', 'create', '--assignee-object-id', $principal.id, '--assignee-principal-type', 'ServicePrincipal', '--role', $assignment.role, '--scope', $assignment.scope)
        Write-Host "Assigned $($assignment.role) on $($assignment.scope)."
    }
}

$variables = @{
    AZURE_CLIENT_ID = $registration.appId
    AZURE_TENANT_ID = $account.tenantId
    AZURE_SUBSCRIPTION_ID = $account.id
    APP_RESOURCE_GROUP = $group
    APP_NAME = $App
    PLAN_RESOURCE_ID = $plan[0].id
    POSTGRES_HOST = $server[0].fullyQualifiedDomainName
    DATABASE_NAME = $App.Replace('-', '_')
    APPLICATIONINSIGHTS_CONNECTION_STRING = $insights.connectionString
    APP_LOCATION = $plan[0].location
}
$variablePages = @(Read-Gh @("$environmentApi/variables?per_page=100", '--paginate', '--slurp'))
$existingVariables = @($variablePages | ForEach-Object { $_.variables })
foreach ($name in $variables.Keys) {
    $existing = @($existingVariables | Where-Object { $_.name -ceq $name })
    if ($existing.Count -eq 0) {
        Write-Gh 'POST' "$environmentApi/variables" @{ name = $name; value = $variables[$name] }
        Write-Host "Created production variable $name."
    } elseif ($existing[0].value -cne $variables[$name]) {
        Write-Gh 'PATCH' "$environmentApi/variables/$name" @{ name = $name; value = $variables[$name] }
        Write-Host "Updated production variable $name."
    }
}
Write-Host 'Next: complete Deploy 10 database setup, then create the first release tag.'
