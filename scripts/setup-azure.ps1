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
$database = $App.Replace('-', '_')
if ($database -in @('postgres', 'template0', 'template1', 'azure_sys', 'azure_maintenance')) {
    throw 'The app name conflicts with a PostgreSQL system database.'
}
$appRegistration = "$App-github-deploy"
$registrationMarker = "app-starter setup-azure: $Repo"
$environmentApi = "repos/$Repo/environments/production"

function Read-Gh {
    param([string[]] $Arguments)
    $result = & gh api @Arguments
    if ($LASTEXITCODE -ne 0) { throw "GitHub API command failed: $($Arguments -join ' ')" }
    return (($result -join "`n") | ConvertFrom-Json)
}

# Builds the production subject from what GitHub reports for this repository; stops rather than guess.
function Get-DeploySubject {
    $endpoint = "repos/$Repo/actions/oidc/customization/sub"
    $check = "Check that 'gh auth status' works, then check the output of 'gh api repos/$Repo' and 'gh api $endpoint'."
    try {
        $repository = Read-Gh @("repos/$Repo")
        $oidc = Read-Gh @($endpoint)
    } catch {
        throw "Cannot tell which sign-in subject GitHub sends for $Repo. $check $_"
    }
    if ($repository.full_name -cne $Repo) { throw "Use the repository's exact GitHub name: $($repository.full_name)." }
    $names = "repo:$($repository.full_name)"
    $ids = "repo:$($repository.owner.login)@$($repository.owner.id)/$($repository.name)@$($repository.id)"
    $prefix = [string] $oidc.sub_claim_prefix
    if (($prefix -cne $names -and $prefix -cne $ids) -or
        ($oidc.use_immutable_subject -eq $true -and $prefix -cne $ids)) {
        throw "Cannot tell which sign-in subject format GitHub uses for $Repo. $check sub_claim_prefix must be $names or $ids; use_immutable_subject requires IDs."
    }
    if ($oidc.use_default -eq $true) { return "$($prefix):environment:production" }
    $keys = @($oidc.include_claim_keys)
    if ($oidc.use_default -eq $false -and $keys.Count -eq 2 -and $keys -ccontains 'repo' -and
        ($keys -ccontains 'context' -or $keys -ccontains 'environment')) {
        $parts = @{ repo = $prefix; context = 'environment:production'; environment = 'environment:production' }
        return (($keys | ForEach-Object { $parts[$_] }) -join ':')
    }
    throw "Cannot build the sign-in subject for the OIDC customisation on $Repo. $check Set-up supports the default subject, or only the keys repo and context (or environment)."
}

$requiredCommands = if ($Apply) { @('az', 'gh', 'psql') } else { @('gh') }
foreach ($command in $requiredCommands) {
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) {
        throw "$command is required."
    }
}
$subject = Get-DeploySubject

if (-not $Apply) {
    Write-Host "Dry run: prepare $group and $identity using shared resources in $sharedGroup."
    Write-Host "Dry run: configure $appRegistration to trust only $subject and assign deploy roles."
    Write-Host "Dry run: configure $Repo production variables and allow only v* tags, removing other deployment policies."
    Write-Host "Dry run: create database $database and its Entra login through a temporary firewall rule."
    Write-Host 'Use -Apply to make changes, then create the first release tag.'
    return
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
$plans = @(Read-Az @('appservice', 'plan', 'list', '--resource-group', $sharedGroup))
$plan = @($plans | Where-Object { $_.name -ceq "$SharedPrefix-plan" })
if ($plan.Count -ne 1 -or -not $plan[0].id -or -not $plan[0].location) { throw 'Expected exactly one shared App Service plan.' }
$servers = @(Read-Az @('postgres', 'flexible-server', 'list', '--resource-group', $sharedGroup))
$server = @($servers | Where-Object { $_.name -clike "$SharedPrefix-pg-*" })
if ($server.Count -ne 1 -or -not $server[0].fullyQualifiedDomainName) { throw 'Expected exactly one shared PostgreSQL server.' }
$queryStoreMessage = 'Query Store is on for the shared server; turn it off (pg_qs.query_capture_mode = none) before app set-up.'
try {
    $queryCaptureMode = Read-Az @('postgres', 'flexible-server', 'parameter', 'show', '--resource-group', $sharedGroup,
        '--server-name', $server[0].name, '--name', 'pg_qs.query_capture_mode')
} catch {
    throw $queryStoreMessage
}
if ($queryCaptureMode.value -cne 'none') { throw $queryStoreMessage }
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
        $_.name -cne 'github-production' -or
        @($_.audiences).Count -ne 1 -or $_.audiences[0] -cne 'api://AzureADTokenExchange'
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
if ($credentials.Count -eq 0 -or $credentials[0].subject -cne $subject) {
    $file = [System.IO.Path]::GetTempFileName()
    try {
        $credential = @{
            name = 'github-production'
            issuer = 'https://token.actions.githubusercontent.com'
            subject = $subject
            audiences = @('api://AzureADTokenExchange')
        }
        [System.IO.File]::WriteAllText($file, ($credential | ConvertTo-Json -Compress), (New-Object System.Text.UTF8Encoding $false))
        $action = if ($credentials.Count -eq 0) { @('create') } else { @('update', '--federated-credential-id', 'github-production') }
        Write-Az (@('ad', 'app', 'federated-credential') + $action + @('--id', $registration.appId, '--parameters', $file))
    } finally {
        Remove-Item -LiteralPath $file -Force
    }
    Write-Host "Set the production-only federated credential to trust $subject."
} else {
    Write-Host "The production-only federated credential trusts $subject."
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
    DATABASE_NAME = $database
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
$managedIdentity = Read-Az @('identity', 'show', '--resource-group', $group, '--name', $identity)
$user = Read-Az @('ad', 'signed-in-user', 'show')
if (-not $managedIdentity.principalId -or -not $user.userPrincipalName) {
    throw 'The managed identity object ID or signed-in user principal name is missing.'
}
if ($managedIdentity.principalId -notmatch '^[0-9a-fA-F-]{36}$') { throw 'Invalid managed identity object ID.' }
$ip = (Invoke-RestMethod -Uri 'https://api.ipify.org').Trim()
$address = $null
if (-not [System.Net.IPAddress]::TryParse($ip, [ref] $address) -or
    $address.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or $ip -eq '0.0.0.0') {
    throw 'Could not determine the laptop public IPv4 address.'
}
$firewallRule = "setup-$([guid]::NewGuid().ToString('N'))"
$previousSslMode = $env:PGSSLMODE
$cleanupError = $null
try {
    Write-Az @('postgres', 'flexible-server', 'firewall-rule', 'create', '--resource-group', $sharedGroup,
        '--server-name', $server[0].name, '--name', $firewallRule, '--start-ip-address', $ip, '--end-ip-address', $ip)
    Start-Sleep -Seconds 120
    $token = Read-Az @('account', 'get-access-token', '--resource', 'https://ossrdbms-aad.database.windows.net')
    if (-not $token.accessToken) { throw 'Azure did not return a PostgreSQL access token.' }
    $env:PGPASSWORD = $token.accessToken
    $env:PGSSLMODE = 'verify-full'
    $psqlArgs = @('--no-psqlrc', '--no-password', '--set', 'ON_ERROR_STOP=1',
        '--host', $server[0].fullyQualifiedDomainName, '--username', $user.userPrincipalName)
    $queryStoreSql = @"
DO `$setup`$
BEGIN
  IF EXISTS (SELECT 1 FROM query_store.query_texts_view) OR EXISTS (SELECT 1 FROM query_store.qs_view) THEN
    RAISE EXCEPTION 'Query Store has retained data; as the server admin, run SELECT query_store.qs_reset(); in azure_sys (this permanently deletes it), then rerun setup';
  END IF;
END
`$setup`$;
"@
    $queryStoreSql | & psql @psqlArgs --dbname azure_sys
    if ($LASTEXITCODE -ne 0) { throw 'Query Store retained data check failed.' }
    $sql = @"
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
REVOKE CONNECT ON DATABASE template1 FROM PUBLIC;
DO `$setup`$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_database d, LATERAL aclexplode(coalesce(d.datacl, acldefault('d', d.datdba))) a
    WHERE d.datallowconn AND d.datname NOT IN ('$database', 'azure_sys', 'azure_maintenance')
      AND a.grantee = 0 AND a.privilege_type = 'CONNECT'
  ) THEN
    RAISE EXCEPTION 'Another database permits PUBLIC connections; restrict it before app setup';
  END IF;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$identity') AND NOT EXISTS (
    SELECT 1 FROM pgaadauth_list_principals(false)
    WHERE rolename = '$identity' AND "objectId" = '$($managedIdentity.principalId)' AND "principalType" = 'service'
      AND "isAdmin" = 0 AND "isMfa" = 0
  ) THEN
    RAISE EXCEPTION 'Existing database role does not match the app managed identity';
  END IF;
END
`$setup`$;
SELECT * FROM pgaadauth_create_principal_with_oid('$identity', '$($managedIdentity.principalId)', 'service', false, false)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$identity');
DO `$setup`$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_database WHERE datallowconn AND datname NOT IN ('$database', 'azure_sys', 'azure_maintenance')
      AND has_database_privilege('$identity', oid, 'CONNECT')
  ) THEN
    RAISE EXCEPTION 'App role already has access to another database';
  END IF;
END
`$setup`$;
SELECT format('CREATE DATABASE %I', '$database')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = '$database') \gexec
REVOKE ALL ON DATABASE "$database" FROM PUBLIC;
DO `$setup`$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_roles r
    WHERE right(r.rolname, 3) = '-id' AND r.rolname <> '$identity'
      AND has_database_privilege(r.oid, '$database', 'CONNECT')
  ) THEN
    RAISE EXCEPTION 'Another app role already has access to this database';
  END IF;
END
`$setup`$;
GRANT CONNECT ON DATABASE "$database" TO "$identity";
"@
    $sql | & psql @psqlArgs --dbname postgres
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL database and login setup failed.' }
    "GRANT USAGE, CREATE ON SCHEMA public TO `"$identity`";" | & psql @psqlArgs --dbname $database
    if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL schema grant failed.' }
} finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    $token = $null
    $env:PGSSLMODE = $previousSslMode
    try {
        Write-Az @('postgres', 'flexible-server', 'firewall-rule', 'delete', '--resource-group', $sharedGroup,
            '--server-name', $server[0].name, '--name', $firewallRule, '--yes')
    } catch {
        $cleanupError = $_
        Write-Warning "Could not delete firewall rule $firewallRule on server $($server[0].name); it may remain open." -WarningAction Continue
    }
}
if ($cleanupError) { throw $cleanupError }
Write-Host 'Database setup complete. Create the first release tag.'
