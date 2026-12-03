# Agent operations

## Resolve and validate the instance

1. Identify the authorized local database or the exact private Drive folder. For Drive, resolve and download the active publication by file ID using the [Drive protocol](FORK_PUBLISH.md). Preserve its pointer bytes if the task includes publishing. Run the verified build from the selected publication.
2. On a local database, use a compatible checkout and a read-only SQLite connection to check `PRAGMA integrity_check` and `PRAGMA foreign_key_check`. For Drive, the `verify` command performs those checks.
3. Run `actions.py describe` to obtain the revision, account IDs, categories, and allowed fields. Use `show --position-id ID` for a known record and `show-month --month YYYY-MM-01` for income and observed balances. Clarify ambiguous matches.

## Analyze

```sh
python finance_dashboard/migration/runtime.py --db "$DB" --output "$OUT/plan.json"
```

The default run covers the instance horizon. Use `--until YYYY-MM-01` to shorten it. Read monthly rows within the relevant scope. Use `amounts_exact` for further calculations and `amounts` for display. Explain whether a balance is observed, projected, or derived. When the opening balance is unknown, the dashboard can show cumulative cash flow. Missing monthly income prevents a full plan.

For consistent CSV and JSON outputs, use `actions.py export --db "$DB" --output "$OUT/snapshot"` with a new output directory. Keep read-only results local unless the task explicitly requests sharing or publication.

## Apply changes

Copy the verified database to a separate working path and preserve the original. Follow the [Action contract](FORK_ACTIONS.md). After the last requested action, verify the revision, SQLite integrity, and financial effects. After a partial failure, preserve the working copy and identify committed request IDs. Resume a failed upload from the working revision rather than resubmitting its financial actions.

Publish only if the task calls for it. Follow the [Drive protocol](FORK_PUBLISH.md). Describe separately what was applied locally and what was verified in Drive.

## Report results

State the instance and revision, the affected records or months, relevant amounts or changes, and missing inputs. For a blocked task, name the exact capability or check that failed. Include a dashboard link only after verifying the active publication. Keep private details within the authorized context.
