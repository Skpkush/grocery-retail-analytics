# R2-06: Fabric setup, access matrix, cost controls; no credential in Git

Plan task: "docs/fabric_setup.md, access matrix and cost controls; no credential in Git".

## Delivered

| Piece | File |
|---|---|
| Setup guide: capacity, workspace and items, service principal, every setting and where its value lives, local tools, first-run commands | `docs/fabric_setup.md` |
| Access matrix: owner (Admin), service principal (Contributor, no Azure role), report readers (Viewer, needed for RLS in R3-03), reviewers (none); secret rotation and leak response | `docs/fabric_setup.md`, Access matrix |
| Cost controls: trial first, F2 paused when idle, weekly schedule only, no Spark, budget alerts, storage, capacity metrics | `docs/fabric_setup.md`, Cost controls |
| Every setting by name, no values | `.env.example` |
| Secret file types ignored (`.env.*`, `*.pem`, `*.pfx`, `*.p12`, `*.key`, `credentials.json`) | `.gitignore` |
| Credential scan of the tracked files and every commit | `scripts/check_no_credentials.py`, run in CI (`.github/workflows/ci.yml`, full history checkout) |
| Scanner tests | `tests/test_no_credentials.py` |

## Results

| Check | Result | Evidence |
|---|---|---|
| Tracked files | 386 scanned, **0 findings** (390 with this evidence folder staged, also 0) | `credential_scan.log` |
| History | 46 commits on all branches scanned, **0 findings** | `credential_scan.log` |
| The scanner finds secrets | Catches a fake secret of each of 6 formats: Entra client secret, OpenAI key, GitHub token, private key, Azure storage key, JWT. The printed finding never contains the secret. | `tests/test_no_credentials.py` |
| Literal values | Catches a literal in YAML (`client_secret: "..."`), in a connection string (`Pwd=...`), in `.env` style (`OPENAI_API_KEY=...`) and in code (`password = "..."`) | same |
| No false alarms | Passes `{{ env_var(...) }}`, `${{ secrets.X }}`, `os.getenv(...)`, `os.environ[...]`, `credential.get_token(...)`, prose and `<placeholders>` | same |
| History catches what the tree no longer shows | A temporary repository where a token was committed and then replaced by a reference: the tree scan is clean, the history scan finds the one token | same |
| Settings | `profiles.yml` takes every Fabric connection value from `env_var()`. `.env.example` lists every setting the code reads (dbt profile, sources, freshness macro, loader, load workflow, app), with tenant, client, secret, endpoint, workspace and API key left empty. | same |
| CI | The CI job checks out the full history and runs `check_no_credentials.py --history` | `tests/test_no_credentials.py::test_ci_runs_the_credential_check_on_the_whole_history` |

Full suite: 253 passed, 3 skipped (`pytest.log`); `ruff check .` is clean.

## Sources for the Fabric facts in the guide

These Microsoft Learn pages were checked on 21 Dec 2026:

- [Fabric permission model](https://learn.microsoft.com/en-us/fabric/security/permission-model): what each workspace role can do.
- [Service principals in Fabric Data Warehouse](https://learn.microsoft.com/en-us/fabric/data-warehouse/service-principals): the "Service principals can use Fabric APIs" tenant setting, and the first-token behaviour.
- [Pause and resume your capacity](https://learn.microsoft.com/en-us/fabric/enterprise/pause-resume): no billing while paused, and overages settled on pause.
- [Fabric trial capacity](https://learn.microsoft.com/en-us/fabric/fundamentals/fabric-trial): 60 days, F4 or F64, and a 14-day grace period.

Not confirmed from an official source:
- **The F2 hourly price.** The guide points to the pricing page instead of quoting a number.
- **The exact Azure CLI extension behind `az fabric capacity suspend`.** The guide says to check `--help`.

## Not done here

Nothing was created in Azure or Fabric: no capacity, workspace, service principal or
GitHub secret. Creating them is the first part of R2-07, which the project owner runs
by following `docs/fabric_setup.md`.
