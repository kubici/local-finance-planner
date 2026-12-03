# Agent installation protocol

## Required inputs

- An authorized checkout of the fork or a verified runtime package. Use Python 3.11 or later and run commands from the project or package root.
- A start month and an exclusive end month in `YYYY-MM-01` format. Supply the start explicitly to avoid relying on the machine clock.
- A new database path outside the code directory. Use [Agent operations](AGENT_OPERATIONS.md) for an existing instance.
- For Drive publication, identify the exact private target folder and check your capabilities. If a capability is missing, preserve the local result and report the blocker.

## Create the instance

```sh
python tools/init_instance.py --db ../finance-data/work.sqlite \
  --start 2030-01-01 --until 2031-01-01
python finance_dashboard/migration/actions.py describe \
  --db ../finance-data/work.sqlite
```

These dates are synthetic. Initialization creates revision 1 with a new instance ID and refuses to overwrite a file. If the target already exists, confirm that it is the intended existing instance or choose a separate path for a requested new one.

## Optional initial configuration

Pass a private JSON file with `--config PATH`. All top-level keys are optional. [Synthetic setup example](../examples/instance-setup.json)

| Key | Shape and meaning |
| --- | --- |
| `categories` | Unique, non-empty category names. The default is `Household`. |
| `accounts` | Objects with non-empty string `id` and `name`. Optional fields are `institution`, `account_type`, and `ownership`. Ownership is `household`, `person_a`, or `person_b`. Account types `space` and `joint_bank_account` appear in the contributions view. Use account IDs in actions. |
| `openings` | Map `household`, `person_a`, or `person_b` to confirmed opening balances as signed EUR decimal strings. Omit unknown scopes. |
| `actions` | Ordered objects with exactly `action` and `values`. Initialization applies them to the new database within revision 1. Use the full [Action contract](FORK_ACTIONS.md) for later changes. |

Supply confirmed inputs only. Collect monthly income for both people over the entire period, including months with explicitly confirmed zero income. Until the inputs are complete, actions can be saved and the dashboard displays setup instructions. The portable CLI sets categories, accounts, and opening balances at setup. If asked to change them later, clarify the intended change and preserve the existing instance.

## Verify the result

Record the instance ID, revision, horizon, and intended scopes. Check the configured values with `describe` and inspect a month with `show-month`. When the required income inputs are present, compute a local plan using [Agent operations](AGENT_OPERATIONS.md). Publish only when requested, using the [Drive protocol](FORK_PUBLISH.md).
