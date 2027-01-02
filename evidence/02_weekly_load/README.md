# Weekly Fabric load, with a service principal (R2-04)

**Status: passed when started by hand on GitHub (24 and 28 Dec 2026). Not yet seen running on its schedule.** The
first scheduled run, due on 28 Dec 2026, never started. The next is due on 4 Jan 2027, 06:23 UTC.

`.github/workflows/fabric-load.yml` ran on GitHub's own machine and signed in to Fabric as the service
principal `retail-fabric-loader`, not as the project owner.

| Check | Result | Evidence |
|---|---|---|
| Land the 8 source files and deliver them | 8 of 8 tables checked, 22,627,890 rows, **0 written** because nothing had changed | `load.log`, [run](https://github.com/Skpkush/grocery-retail-analytics/actions/runs/51564815546) |
| The delivery as recorded in the Lakehouse | 8 tables, all "unchanged", 0 written, 22,627,890 rows in place | `Tables/delivery_manifest`, read back with the owner's account |
| The load of 28 Dec, started by hand because the scheduled one was missing | 8 of 8 tables checked, 22,627,890 rows, **0 written** | `load_2026-12-28.log`, [run](https://github.com/Skpkush/grocery-retail-analytics/actions/runs/52295119818) |
| A key Microsoft rejects | Nothing is delivered | `load_wrong_secret.log`, [run](https://github.com/Skpkush/grocery-retail-analytics/actions/runs/51557175897) |

## A scheduled run that never started

The run due on 28 Dec 2026 at 06:00 UTC had not started by 12:29 UTC, when the load was started by hand. The
workflow was active, and the same load passed by hand on 24 and 28 Dec, so the load itself was not the problem.
GitHub says scheduled runs can be delayed or dropped at busy times, most often at the start of an hour. That is
the likely cause, not a proven one. The schedule moved from 06:00 to 06:23 UTC. That makes a missed run less
likely, not impossible, and nothing sends an alert when a run does not start.

## A failed load that looked successful

The first run failed to sign in, yet GitHub marked it green. The step ran `python ... | tee delivery.md`, and
GitHub's default shell reports only the last command in a pipe, which was `tee`. On a schedule nobody watches,
that would have hidden every failure. The step now uses `shell: bash`, which stops on a failure anywhere in the
pipe, and `tests/test_fabric_load.py` fails if any workflow step has the same problem.

## Access

The service principal is a Contributor on this one workspace, the lowest workspace role that can write. It has no
Azure role. Its key lasts 90 days and is stored only in GitHub's secrets. The tenant setting for service principals
was not changed: the load worked without it. The dbt release, which connects to the Warehouse, has not been run as the
service principal.

## What this does not do

- It refreshes the Lakehouse's source tables only. Building, testing and publishing the Warehouse is still a
  release someone starts (`docs/recovery.md`).
- The data is a fixed 2017 set, so a weekly run finds nothing new. No changed file has been delivered this way.
- The Fabric trial ends around 20 Feb 2027. Scheduled runs after 19 Feb stop with a notice and load nothing, instead of
  failing every Monday (`LAST_SCHEDULED_DAY`). `tests/test_fabric_load.py` runs that step for dates before and after;
  it has not been seen on GitHub, where it first matters on 22 Feb 2027.
