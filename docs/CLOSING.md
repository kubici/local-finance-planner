# Agent month-end reconciliation

Use this workflow for a requested reconciliation. Review possible matches to plan items, internal transfers, and reimbursements with the requester. The matches are candidates.

## Generate a review report

The working database must have a calculable base plan. Store CSVs, configuration, reports, and approvals outside the repository. Set the inclusive `start` and exclusive `end` to month-start dates. Paths in `sources` are relative to the configuration file.

```json
{
  "start": "2030-01-01",
  "end": "2030-02-01",
  "sources": [
    {
      "id": "sample-january",
      "path": "example.csv",
      "account": "household",
      "delimiter": ",",
      "columns": {"date": "Booking date", "amount": "EUR"}
    }
  ]
}
```

Use optional source settings `encoding`, `date_format`, `decimal_separator`, `group_separator`, and `currency` when needed. The column mapping also accepts `currency`, `reference`, `external_id`, and `category`. Optional `categories` maps CSV categories to supported classes in the [parser](../finance_dashboard/migration/closing.py).

```sh
python finance_dashboard/migration/closing.py --db "$DB" stage \
  --config "$CONFIG" --output "$REPORT"
```

Save the output `report_sha256` and revision. Review `source_conflicts`, suggested matches, and actual versus projected balance differences. Confirm whether each relevant transaction is already represented in an observed balance before proposing an edit.

## Apply approved changes

The approval file contains `confirmed: true`, `report_sha256`, `request_id`, `reason`, and `changes`. Optional `transaction_decisions` maps actual report transaction IDs to objects with a Boolean `already_in_ist` field and a non-empty `note`. Each change has exactly `action`, `values`, `reason`, and `phase`. Use `historical` for the closing interval and `future` starting from its exclusive end. See the [phase-specific action lists](../finance_dashboard/migration/closing.py). For a review-only request, stop after producing the report.

```sh
python finance_dashboard/migration/closing.py --db "$DB" apply \
  --report "$REPORT" --approval "$APPROVAL"
python finance_dashboard/migration/closing.py --db "$DB" apply \
  --report "$REPORT" --approval "$APPROVAL" --commit
```

The first invocation previews the changes. Check the preview and the approved decisions before committing. A successful batch advances the revision once. Failure rolls back the batch. If the underlying revision changed, regenerate the report and reconfirm the changes. Keep bank exports and review reports in the authorized private workspace.
