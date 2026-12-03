# Agent action contract

## Resolve fields from the instance

Use `python finance_dashboard/migration/actions.py describe --db "$DB"` to get the revision, allowed fields, horizon, account IDs, scopes, and rules. Use `show --db "$DB" --position-id ID` to inspect a known item and `show-month --db "$DB" --month YYYY-MM-01` to inspect income and observed balances.

| Intent | Action and effect |
| --- | --- |
| Record income | `income.set` updates one month. `income.set_period` replaces values in an explicit interval with an exclusive end. |
| Record monthly figures | `month.record` saves at least one non-empty `income` or `ist` mapping atomically for a month. |
| Record or clear an actual balance | `bar.set_ist` and `bar.clear_ist` apply to a supported scope and month. Clearing an observation resumes the projection. |
| Maintain recurring costs | Use `fixed.create` to create an item, `fixed.change` for a dated component state, and `fixed.end` to end a component. Confirm before discarding scheduled states. `fixed.update` changes the whole item and may affect earlier periods. |
| Maintain one-off items | Use `large.create`, `large.update`, or `large.set_included`. Included items need a month and allocation. |
| Set savings rules | `savings.set_period` supports a fixed amount or an income fraction. For the latter, provide a fraction between zero and one as a string, plus a rounding increment. Rounding is downward. A limited override allows a prior rule to resume afterward. |
| Maintain a variable budget | `budget.set_period` sets an interval using `household_total` or `per_person` as applicable. `budget.reset_period` restores the underlying budget or removes an additional budget period. |
| Apply a month-end batch | Follow the [month-end workflow](CLOSING.md). |

Use month-start dates and exclusive end dates. Supply `null` for open-ended intervals only where allowed. Money values are EUR decimal strings with up to two fractional digits. Item amounts are non-negative and the action kind determines their effect. Observed balances can be negative. Use the supported `person_a`, `person_b`, or `household` scope as applicable. Existing request keys and error codes are part of the CLI contract.

## Preview, apply, and retry

Save the request outside the checkout. This synthetic example assumes revision 1.

```json
{
  "request_id": "january-income",
  "action": "income.set",
  "expected_revision": 1,
  "reason": "Record January income",
  "values": {"owner": "person_a", "month": "2030-01-01", "amount": "1300.00"}
}
```

```sh
python finance_dashboard/migration/actions.py apply --db "$DB" --request "$REQUEST" --preview
python finance_dashboard/migration/actions.py apply --db "$DB" --request "$REQUEST"
```

1. Inspect `before`, `after`, `impacts`, `issues`, and `plan_status`. With `missing_income`, the action can be saved but complete plan impacts are unavailable.
2. After checking the preview, submit the same request. Verify `committed` and the resulting revision. Use IDs from the committed response for subsequent actions because preview IDs may differ.
3. Preserve the request ID and payload. Retrying an identical completed request returns its recorded result with `replayed`.
4. On `REVISION_CONFLICT`, reload the current state and reevaluate the request before previewing it again. On `REQUEST_ID_CONFLICT`, inspect the previous request for that ID. On `NO_CHANGE`, check whether the intended value is already present.

Verify the final working revision. If publishing is in scope, follow the [Drive protocol](FORK_PUBLISH.md).
