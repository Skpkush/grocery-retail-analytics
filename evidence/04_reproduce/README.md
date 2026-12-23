# Can someone else rebuild this from GitHub?

**Status: passed on the sample (23 Dec 2026), after two fixes.** The project was cloned from GitHub into an empty
folder with a new Python environment, and built by following the README. No file, package or database from the
development copy was used.

Windows 11, Python 3.11.9, branch `release/3-pbi` at `a352e95`. Output: `clean_checkout.log`.

| Step | Result | Time |
|---|---|---:|
| Clone | | 5 s |
| New environment, `pip install -r requirements-dev.txt -e .` | installed | 487 s |
| `dbt deps` | installed | 48 s |
| `dbt build --target ci` | 254 passed, 1 expected warning, 0 errors | 67 s |
| `ruff check .` | clean | 10 s |
| `pytest` | 415 passed, 33 skipped, **1 failed** (fixed, below) | 1,542 s |

The project builds in about 10 minutes, most of it installing packages. The 33 skipped tests need the full data. The test
suite was slow because the same laptop was running a second copy of it; GitHub needs 7 to 11 minutes.

## What it found

| Found | Cause | Fix |
|---|---|---|
| `test_demo_is_kept_out_of_findings` failed | `pip install -e .` writes a list of the project's files into `src/`, and the test read that list as if it were a report. The development copy and GitHub Actions never run that step | The test skips pip's file list |
| The README said the sample builds with 0 warnings | One store in the invented user-to-store mapping isn't in the sample | The README says so. The full data has all the mapped stores and gives no warning |

After the fixes, the clean copy was updated to `105b54d` and the changed test files were run there again: 62 passed, 2 skipped.
The whole suite was not repeated in the clean copy.

**Not covered:** the full data (a 38 MB download, then 20.9 million promotion rows) and Fabric, which needs a workspace
of your own (`../../docs/fabric_setup.md`).
