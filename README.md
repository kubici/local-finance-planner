# Local Finance Planner

Plan household finances for two people. The planner stores income, recurring costs, one-off expenses, budgets, savings rules, and balance observations in a private SQLite database. It projects monthly cash flow and produces an HTML dashboard you can open in your browser.

## How to use it

1. **Build your starting plan.** Tell your agent which months to cover, what each person earns, how you split shared costs, and which recurring expenses and savings rules apply. Supply opening balances only where you know them.
2. **Read the dashboard.** Switch between the household and individual views, choose a period, and expand a month to see the items behind its totals. The report distinguishes actual balances you supplied from projected balances. If an opening balance is missing, use the cumulative cash-flow view to see how the plan changes over time.
3. **Keep the plan current.** Tell your agent what changed and when it takes effect. Ask for a preview, review the impact, and have the agent apply the change and publish an updated dashboard. Download the latest HTML to see that revision.
4. **Review a completed month.** Give the agent confirmed end-of-month balances or ask it to compare a private bank CSV with the plan. Review suggested matches and decide which corrections to apply.

Examples you can give your agent:

- “Show me our monthly savings and planned contributions to shared accounts for the next six months.”
- “Preview increasing our monthly grocery budget to €450 from March through June. Show the effect on each person.”
- “Record the confirmed household balance at the end of April and publish the updated dashboard.”
- “Compare this January bank export with the plan and list items that need my review.”

The dashboard is read-only. You and your agent make changes in the database, and the planner generates a new copy of the report. The transfers view shows planned contributions and the CSV workflow is for reconciliation. The planner does not move money or connect to a bank.

## Get started

1. Fork this repository on GitHub.
2. Keep the database locally or create a private Google Drive folder for storing and sharing your installation. Keep your financial data and generated reports out of the public fork.
3. Give your agent the link to your fork and, if using Drive, the private folder. Ask it to read `AGENTS.md` and guide you through setup.

Your agent needs Python 3.11 or later. To publish to Drive, it also needs access to the private folder. The repository includes synthetic examples so you can try the workflow before adding your own data.

[Agent documentation](AGENTS.md) · [Optional agent skill](skills/finance-planner/SKILL.md)
