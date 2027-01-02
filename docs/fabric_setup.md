# Fabric setup: workspace, identities, settings, access and cost

How to stand up the Microsoft Fabric side of the project, which is R2-06. It covers:
- the workspace, Lakehouse and Warehouse;
- the service principal that loads and builds;
- every setting the code reads, and where its value lives;
- who can do what (the access matrix);
- how the cost is kept down.

Rule: **no credential in Git.** The repository holds setting *names* only. Values
live in GitHub secrets and variables, or in the shell of the person running the
project. `scripts/check_no_credentials.py --history` checks the tracked files and
every commit, in CI on every push and pull request.

Status: the first full run on Fabric passed on 22 Dec 2026 (R2-07, `evidence/02_fabric_run/README.md`),
signed in as the project owner. The recovery rehearsal passed the same day (R2-08, `evidence/02_recovery/README.md`).
The weekly load ran on GitHub as the service principal on 24 Dec 2026 (`evidence/02_weekly_load/README.md`).
Not run yet: a dbt release as the service principal.

## What gets created

```
Fabric capacity (trial, or F2 paused when idle)
└── workspace: retail-analytics
    ├── Lakehouse  retail_lakehouse   Tables/<8 source tables> + Tables/delivery_manifest   (R2-04 loader)
    ├── Warehouse  retail_warehouse   schema retail (live) + retail_staging (release build)  (dbt, R2-05)
    │                                 reads retail_lakehouse.dbo.<table> by three-part name
    └── Power BI semantic model + report                                                   (Release 3)
```

The Lakehouse and Warehouse must be in **the same workspace**: the Warehouse reads the
Lakehouse tables with three-part names (`models/staging/_sources.yml`).

## Steps

### 0. A work account, if you only have a personal email
Fabric needs a work or school account, so a Gmail or Outlook.com address cannot sign up directly. This route is described in answers on Microsoft's own forum ([Q&A 1](https://learn.microsoft.com/en-us/answers/questions/5911904/how-to-get-access-to-ms-fabric-if-i-dont-have-a-co), [Q&A 2](https://learn.microsoft.com/en-us/answers/questions/5955914/unable-to-sign-up-for-microsoft-fabric-free-trial)). It worked for this project on 22 Dec 2026, and gave an F4 trial:
1. Create an Azure account with the personal email. This creates your own Microsoft Entra directory. Azure may ask for a phone number and a payment card.
2. In the Azure portal, under Microsoft Entra ID → Users, create a user such as `fabric@<directory>.onmicrosoft.com`.
3. Sign in to `app.fabric.microsoft.com` as that user, in a private browser window, and start the trial (step 1).

Microsoft does not guarantee a trial for every directory, and says new ones may be limited to F4 ([Fabric trial](https://learn.microsoft.com/en-us/fabric/fundamentals/fabric-trial)). Use the same `onmicrosoft.com` user for `az login`.

### 1. Capacity
- Use a **Fabric trial** for R2-07 and R2-08. It lasts 60 days and is an F4 or F64 capacity ([Fabric trial](https://learn.microsoft.com/en-us/fabric/fundamentals/fabric-trial)).
- After the trial, create an **F2** capacity in Azure and keep it **paused** when idle (see Cost controls).
- Before the trial ends, assign the workspace to a paid capacity. Otherwise the non-Power BI items (the Lakehouse and Warehouse) are removed after a 14-day grace period.

### 2. Workspace and items
1. Create workspace `retail-analytics` on that capacity.
2. Create Lakehouse `retail_lakehouse` (without schemas, so tables sit under `dbo`) and Warehouse `retail_warehouse`.
3. Copy the Warehouse's **SQL connection string** from its settings. This is `FABRIC_SQL_ENDPOINT`.

### 3. Service principal, for the scheduled load and the dbt release
1. In Microsoft Entra ID, create an app registration, e.g. `retail-fabric-loader`. Create a **client secret** with the shortest expiry that suits you, and note when it expires. Copy its **Value**, not its Secret ID: the Value is shown only once.
2. In the Fabric admin portal, under Tenant settings → Developer settings, a Fabric admin enables **"Service principals can use Fabric APIs"**. Apply it to a security group that contains this service principal, not the whole organization. The weekly load worked without changing this setting. Microsoft says the service principal needs it before it can connect to a Warehouse or SQL analytics endpoint ([Service principals in Fabric Data Warehouse](https://learn.microsoft.com/en-us/fabric/data-warehouse/service-principals)).
3. In the workspace, use Manage access to add the service principal as **Contributor**. That is the lowest workspace role that can write to the Lakehouse and Warehouse ([Fabric permission model](https://learn.microsoft.com/en-us/fabric/security/permission-model)).
4. Microsoft notes that a new service principal's first connection can show misleading "file not found" or permission errors until its first successful API call. If the first load fails that way, run it again before changing permissions.

### 4. Settings

| Setting | Secret? | Value | Where it is kept | Read by |
|---|---|---|---|---|
| `FABRIC_WORKSPACE` | no | Workspace name or ID | GitHub **variable**; your shell | Loader (OneLake path) |
| `FABRIC_LAKEHOUSE` | no | `retail_lakehouse` | GitHub **variable**; your shell | Loader; dbt sources and freshness |
| `FABRIC_WAREHOUSE` | no | `retail_warehouse` | your shell | dbt `fabric` target |
| `FABRIC_SCHEMA` | no | `retail` (the release build adds `retail_staging`) | your shell | dbt `fabric` target |
| `FABRIC_SQL_ENDPOINT` | no, but keep it private | `<id>.datawarehouse.fabric.microsoft.com` | your shell | dbt `fabric` target |
| `FABRIC_AUTH` | no | `cli` (your own account, after `az login`) or `ServicePrincipal` | your shell | dbt `fabric` target |
| `FABRIC_TENANT_ID` | treat as secret | Entra tenant ID | GitHub **secret**; your shell | Loader, dbt |
| `FABRIC_CLIENT_ID` | treat as secret | App (client) ID | GitHub **secret**; your shell | Loader, dbt |
| `FABRIC_CLIENT_SECRET`, read as `DBT_ENV_SECRET_FABRIC_CLIENT_SECRET` | **yes** | Client secret | GitHub **secret** `FABRIC_CLIENT_SECRET`; your shell | Loader, dbt. dbt masks `DBT_ENV_SECRET_*` values in its logs. |
| `OPENAI_API_KEY` | **yes**, optional | API key | your shell, or `.streamlit/secrets.toml` (git-ignored) | The app's LLM-written SQL only |

`.env.example` lists every name with no values. To work locally, copy it to `.env`,
which is git-ignored, fill it in, and load it into your PowerShell session:

```powershell
Get-Content .env | Where-Object { $_ -match '^[A-Z_]+=.+' } | ForEach-Object { $name, $value = $_ -split '=', 2; Set-Item "env:$name" $value }
```

**In GitHub:**
- Under Settings → Secrets and variables → Actions, add the two **variables** and the three **secrets**.
- Only `.github/workflows/fabric-load.yml` reads them. `tests/test_fabric_load.py` checks that the workflow takes credentials only from `secrets.*`.
- Until the variables exist, the scheduled load stops after a notice and changes nothing.

### 5. Local tools, for running dbt against Fabric
- `pip install -r requirements.txt -r requirements-fabric.txt`. This installs dbt-fabric and the Delta writer.
- No separate ODBC driver: dbt-fabric 1.12 uses `mssql-python`, which brings its own.
- **Azure CLI**, for `FABRIC_AUTH=cli` and for loading without a secret. Install it, open a new terminal, then sign in as the Fabric user. The option is for a user with no Azure subscription.

```powershell
winget install --exact --id Microsoft.AzureCLI
```
```powershell
az login --allow-no-subscriptions
```

### 6. First run (R2-07, run by the project owner)

For this run, sign in as yourself (`FABRIC_AUTH=cli`). The service principal in step 3 is only needed for the scheduled load.
Load `.env` first (step 4), with the project's virtual environment active.

```powershell
$env:PYTHONPATH = "src"; python -m retail.ingest
```
```powershell
$env:PYTHONPATH = "src"; python -m retail.fabric_load
```
```powershell
dbt deps; dbt source freshness --target fabric
```
```powershell
$env:PYTHONPATH = "src"; python -m retail.release --target fabric
```

This rebuilds all history (a full refresh), so corrections to old data are always picked up.
`--incremental` rereads only the latest days (`docs/recovery.md`, F04).

Then compare every published table, and the 23 control totals, with the DuckDB build.
This only reads from Fabric:

```powershell
$env:PYTHONPATH = "src"; python scripts/fabric_parity.py --out evidence/02_fabric_run/parity.md
```

If dbt reports an invalid object name for a Lakehouse table straight after the load, the
SQL analytics endpoint may not have caught up with the new Delta files. Open the endpoint
in Fabric, refresh it, and run the command again.

The recovery rehearsal (R2-08) is `python scripts/recovery_rehearsal.py`. It takes about 16 minutes and publishes a
deliberately wrong product for part of that time. Its last step puts the original data back.

### 7. Publish the report (R3-06)

With `.env` loaded and `az login` done, as in step 6:

```powershell
python scripts/publish_report.py
```
```powershell
python scripts/service_check.py
```

- The first command builds the Direct Lake model with your settings (`powerbi/build/`, git-ignored),
  creates or updates the model and the report in the workspace, and refreshes the model.
- The second asks the published model for the 170 reconciled values and compares them with SQL. Run it
  after every publish: **Direct Lake can give a different answer from the Import model.** It adds an empty
  row to every table on the "one" side of a relationship, even when every key matches, so
  `COUNTROWS ( ALL ( Household ) )` returned 2,470 instead of 2,469. Measures use `ALLNOBLANKROW` for this.

**Give a reader access.** Do the first step once, by hand; later publishes keep it, the shares and the role members.

1. Model settings > Gateway and cloud connections: use a cloud connection to the Warehouse with a fixed sign-in and
   single sign-on **off**. Otherwise every reader needs their own access to the Warehouse, where the store role doesn't apply.
2. Report > Manage permissions > Direct access: add the reader. Clear "Allow recipients to share" and "build content".
   Don't use the Share button's default link: it can let everyone in the organisation view and share.
3. Model > Security: add the reader to **Store Scope** (their stores) or **National** (every store).
4. Store Scope only: add one row per store to the Warehouse table `pbi_store_access`, then refresh the model. With no row they
   see nothing. The table is built from `seeds/powerbi/rls_store_access.csv`, which holds made-up names: a release replaces
   rows added by hand, and real names must not go into Git.

**Take access away.** Remove the share and the role membership. If you only change the store mapping, refresh the model and
check that it has the new rows: a refresh can report "Completed" and still use the old ones for a short time.

**Test it.** `scripts/service_access.py` compares what a test user sees with SQL; its first lines say how to run it.

## Access matrix

Least privilege: each identity has only the access its job needs, on this one workspace.

| Identity | Who | Fabric workspace role | Fabric items | Azure (capacity resource) | Credential, kept in |
|---|---|---|---|---|---|
| Project owner | Owner of the repository | **Admin**: the only role that can delete the workspace or add admins | All | Owner or Contributor: pause, resume, resize, budget | Own Entra account with MFA; never stored |
| `retail-fabric-loader` service principal | GitHub Actions and the release runner | **Contributor**: create and write items, but cannot add people or share | Writes Lakehouse tables and builds the Warehouse schemas `retail` and `retail_staging` | **None** | Client secret: GitHub secret `FABRIC_CLIENT_SECRET`, 6-month expiry, rotated |
| Report readers | People who read the Power BI report | **None**: the report is shared with them directly | Read the report and its semantic model, no resharing; one row-level security role | None | Own Entra account |
| Reviewers | Anyone looking at the portfolio | None | None: they see the repository, evidence and screenshots | None | None |

**Notes**
- **The workspace Viewer role is not used for report readers.** It gives read-only access to more than the report: a Viewer can query Lakehouse tables only through the SQL analytics endpoint, and change nothing.
- **Row-level security (R3-03, F10) doesn't restrict people who can edit the model:** Admin, Member and Contributor. So report readers never get those roles. Tested in the service with an account that has no workspace role (`evidence/03_service/README.md`).
- **Member is not used.** It adds the right to add people and share, which nothing here needs.
- **The service principal cannot pause the capacity.** It has no Azure role, so a leaked secret could write data but not change billing.
- **Rotating the secret:**
  1. Create a new client secret.
  2. Update the GitHub secret.
  3. Run the load workflow by hand to confirm it works.
  4. Delete the old secret.
- **If a secret leaks:**
  1. Delete it in Entra ID at once.
  2. Create a new one.
  3. Check the workspace's item changes and `release_log`.
  4. If it ever reached Git: rotating is the fix, because rewriting history does not un-leak it. Then add the pattern to `scripts/check_no_credentials.py` if the check missed it.

## Cost controls

| Control | How |
|---|---|
| Start free | Do R2-07, R2-08 and Release 3 on the 60-day trial. |
| Smallest paid size | F2, pay-as-you-go: no reservation for a portfolio project. Prices vary by region; see the [Fabric pricing page](https://azure.microsoft.com/pricing/details/microsoft-fabric/) or the Azure pricing calculator. |
| Pause when idle | A paused F capacity is not billed ([Pause and resume](https://learn.microsoft.com/en-us/fabric/enterprise/pause-resume)). Pausing also adds any smoothed or overage usage to the bill, so pause after work, not in the middle of a load. Use the Azure portal, `az fabric capacity suspend` / `resume` (check `--help`, which needs the Azure CLI Fabric extension) or `Suspend-AzFabricCapacity` in PowerShell. |
| Only run on purpose | The scheduled load runs once a week (Mondays 06:23 UTC), one at a time, with a 60-minute timeout. CI never connects to Fabric: the Fabric check is the offline compile. dbt runs on Fabric only when you start a release. |
| The schedule and pausing | A paused capacity cannot take a load. Either resume it before Monday's run and pause it afterwards, or turn the schedule off (Actions → Fabric load → Disable workflow) and run the load by hand. |
| The schedule and the trial | After `LAST_SCHEDULED_DAY` in the workflow (19 Feb 2027, the day before the trial ends) a scheduled run stops with a notice and loads nothing, so it does not fail every Monday. A run started by hand still loads. On a paid capacity, move the date. |
| Budget alert | An Azure budget on the capacity's resource group, with alerts at 50%, 80% and 100% of a monthly amount you choose. |
| No Spark | The loader writes Delta with delta-rs from GitHub Actions, and dbt runs T-SQL. No notebooks or Spark pools consume capacity. |
| Storage | OneLake storage is billed separately from compute. The release keeps a staging copy of each published table, which roughly doubles the Warehouse's storage. A Lakehouse reload leaves old Delta files until table maintenance removes them. Delete the workspace's items when the project is no longer shown. |
| Watch it | The Microsoft Fabric Capacity Metrics app shows usage per item and operation. |

## Checks in this repository

| Check | What it proves |
|---|---|
| `scripts/check_no_credentials.py --history` (CI) | No credential format and no literal secret value in any tracked file. No credential format in any line ever committed on any branch. No secret file (`.env`, `*.pem`, `*.pfx`...) tracked. |
| `tests/test_no_credentials.py` | The scanner finds planted secrets of each kind (including one committed and then removed), and passes references such as `{{ env_var(...) }}` and `${{ secrets.X }}`. `profiles.yml` takes every Fabric value from the environment. `.env.example` lists every setting with no secret value. |
| `tests/test_fabric_load.py` | The scheduled load takes credentials only from `secrets.*` and locations only from `vars.*`, can only read the repository, and stops once the trial is over. |
| `scripts/fabric_parity.py` (`tests/test_fabric_parity.py`) | After a run: every published table and control total on Fabric equals the DuckDB build. The tests use a stand-in connection, not Fabric. |
| `scripts/fabric_compile_offline.py` | Models, tests, snapshots and the release batch compile for Fabric with no connection. |
