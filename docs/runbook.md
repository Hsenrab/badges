# Recovery runbook

## Task chain doesn't react

Look in Actions for a **Startup failure** on **Task chain 1: review**. For a
public repository, check **Settings > Actions > Policies** and allow
`pull_request_target` for `.github/workflows/task-chain-1-review.yml`. Check
inherited policies too; setup cannot confirm every workflow pattern or parent policy.

## Deploy recovery

The Azure setup script and Deploy workflow must be in place before using this
runbook. Run commands on your Windows laptop in PowerShell, with Azure CLI,
GitHub CLI and PostgreSQL 17 command-line tools installed.

On Azure, startup collects static files after migrations and before Gunicorn.
WhiteNoise serves the collected files with compressed, hashed filenames.

If Deploy fails at Azure sign-in, rerun `.\scripts\setup-azure.ps1 -App <name> -Repo <owner/repo> -SharedPrefix <prefix> -Apply` and check that the subject it trusts matches the one in the failed run's hint.

## Roll back code

In GitHub, find the previous working `vX.Y.Z` release tag and the current
release tag. From the app repository, run:

```powershell
$currentReleaseTag = "<current release tag>"
$previousWorkingTag = "<previous working release tag>"
gh workflow run deploy.yml --ref $currentReleaseTag -f "tag=$previousWorkingTag"
if ($LASTEXITCODE -ne 0) { throw "Could not start the rollback." }
```

In **Actions → Deploy**, watch the run and check that the app works. The
workflow runs from the current release tag but deploys the previous tag.
Database changes must be additive only (DEC-92), so the older code can still
work with the newer database. Rolling back code does not undo database changes.
The secret key lives in the web app's settings; each deploy keeps it, and rolling back code does not change it.

## Restore the database

Use this only if rolling back code is not enough. Azure keeps automatic backups
for 30 days. Find the **bad** Deploy run's start time in its run summary or
the Actions list and use that time in UTC, for example
`2026-12-14T22:30:00Z` (DEC-93). This restores the whole shared server to a
**new** server, not just one app's database. Data written after that time will
not be on the copy. Do not overwrite the original server or other apps'
databases. If the Actions list shows local time, convert it to UTC first.

Sign in as the PostgreSQL Entra administrator and select the correct Azure
subscription. Fill in these values from Azure and your app setup:

```powershell
Get-Command az, psql -ErrorAction Stop | Out-Null
az login
if ($LASTEXITCODE -ne 0) { throw "Azure sign-in failed." }
$subscriptionId = "<Azure subscription ID>"
az account set --subscription $subscriptionId
if ($LASTEXITCODE -ne 0) { throw "Could not select the subscription." }
$App = "<app name>"
$Repo = "<GitHub owner/repository>"
$SharedPrefix = "<shared infrastructure prefix>"
$sharedGroup = "$SharedPrefix-shared-rg"
$group = "$App-rg"
$identity = "$App-id"
$database = $App.Replace('-', '_')
$serverName = "<original PostgreSQL server name, without the hostname suffix>"
$restoreName = "<new globally unique PostgreSQL server name>"
$restoreTime = "<bad deploy run start time in UTC>"
$postgresAdministratorName = "<PostgreSQL Entra administrator user principal name>"
```

Restore into the same region as the source (`swedencentral` by default):

```powershell
az postgres flexible-server restore `
  --resource-group $sharedGroup `
  --name $restoreName `
  --source-server $serverName `
  --restore-time $restoreTime
if ($LASTEXITCODE -ne 0) { throw "Restore failed; check Azure before retrying." }
```

If Azure reports `RegionalAllocationFailed`, wait and retry later. Check for a
partially created server before retrying. The copy costs money while it exists.

Once the server is ready, check its Entra authentication and administrator in
the Azure portal. To inspect its databases and identity logins, allow your
laptop's current public IPv4 address temporarily. Replace the placeholder;
use a new rule name, not an existing one. The command removes the rule and
the short-lived Entra token even if a query fails.

```powershell
$operatorIp = "<your laptop's current public IPv4 address>"
$restoreFirewallRule = "restore-$([guid]::NewGuid().ToString('N'))"
try {
  az postgres flexible-server firewall-rule create `
    --resource-group $sharedGroup --server-name $restoreName `
    --name $restoreFirewallRule --start-ip-address $operatorIp --end-ip-address $operatorIp
  if ($LASTEXITCODE -ne 0) { throw "Could not create the temporary firewall rule." }
  Start-Sleep -Seconds 120
  $env:PGPASSWORD = az account get-access-token --resource-type oss-rdbms --query accessToken -o tsv
  if ($LASTEXITCODE -ne 0 -or -not $env:PGPASSWORD) { throw "Could not get an Entra token." }
  psql --set ON_ERROR_STOP=1 "host=$restoreName.postgres.database.azure.com port=5432 dbname=postgres user=$postgresAdministratorName sslmode=require" `
    -c "SELECT datname FROM pg_database;" `
    -c "SELECT rolname, rolcanlogin FROM pg_roles WHERE rolcanlogin;" `
    -c "SELECT * FROM pg_catalog.pgaadauth_list_principals(false);" `
    -c "SELECT r.rolname, d.datname, has_database_privilege(r.oid, d.oid, 'CONNECT') AS can_connect FROM pg_roles r CROSS JOIN pg_database d WHERE r.rolcanlogin AND d.datallowconn;"
  if ($LASTEXITCODE -ne 0) { throw "Could not inspect the restored server." }
} finally {
  Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
  az postgres flexible-server firewall-rule delete `
    --resource-group $sharedGroup --server-name $restoreName `
    --name $restoreFirewallRule --yes
  if ($LASTEXITCODE -ne 0) { Write-Warning "Check and remove the temporary firewall rule in Azure." }
}
```

Confirm `$database` appears, `$identity` is a login in both role and
Entra principal results, and its `can_connect` for that database is true.
Compare its `objectId` with the separate managed identity's principal ID:

```powershell
az identity show --resource-group $group --name $identity --query principalId -o tsv
if ($LASTEXITCODE -ne 0) { throw "Could not read the app identity." }
```

If the database, login, identity or its permissions are missing, do not switch
the app yet. For the original server, rerun
[`scripts/setup-azure.ps1`](../scripts/setup-azure.ps1) from the app repository:

```powershell
.\scripts\setup-azure.ps1 -App $App -Repo $Repo -SharedPrefix $SharedPrefix -Apply
if (-not $?) { throw "Azure setup failed." }
```

The script selects the single server matching `$SharedPrefix-pg-*` in the
shared group and updates the Deploy `production` variables, including
`POSTGRES_HOST`. It cannot be pointed at the copy while the original also
matches. If the copy needs repair, stop and resolve this limitation before
switching; do not enable password authentication.

To recover this app, either point only this app at the copy, or copy only its
database back to the original server. Copying back is not automated; preserve
the original first and do not replace other apps' databases. For the switch:

1. Stop the app to prevent further writes while deciding what to keep; switching
   loses this app's writes since the restore time. Ensure the copy allows the
   web app's outbound IPs through its firewall and the managed identity has
   access to the database.

   ```powershell
   az webapp stop --resource-group $group --name $App
   if ($LASTEXITCODE -ne 0) { throw "Could not stop the web app." }
   ```

2. Set the Deploy `production` environment variable `POSTGRES_HOST` to
   `$restoreName.postgres.database.azure.com` so a later deploy does not
   switch it back. In Azure App Service, set `POSTGRES_HOST` to the same value:

   ```powershell
   az webapp config appsettings set --resource-group $group `
     --name $App --settings "POSTGRES_HOST=$restoreName.postgres.database.azure.com"
   if ($LASTEXITCODE -ne 0) { throw "Could not update the web app." }
   ```

3. Start the app and check it can read and write the expected data, and that
   other apps still use the original server. Keep the copy while the app uses
   it; check its backup and firewall settings.

   ```powershell
   az webapp start --resource-group $group --name $App
   if ($LASTEXITCODE -ne 0) { throw "Could not start the web app." }
   ```

When the copy is no longer in use and any needed data is safely retained
elsewhere, delete it (including after a test or a failed attempt):

```powershell
az postgres flexible-server delete --resource-group $sharedGroup --name $restoreName --yes
if ($LASTEXITCODE -ne 0) { throw "Could not delete the restored server; check Azure." }
```

## First restore test

Do this once before an app stores data people type in (badges' recording epic):

- [ ] Choose a Deploy run and record its UTC start time and a new server name.
- [ ] Restore to the new server as above; record how long it takes.
- [ ] Check the app database and managed-identity login, including the identity
      object ID and CONNECT grant. Record whether they survived the restore;
      an actual app login and read/write check is still needed during recovery.
- [ ] Do not repoint the live app for this test. Delete the copy and confirm
      it and the temporary laptop firewall rule are gone.
- [ ] Record any failures or missing steps before relying on this procedure.
