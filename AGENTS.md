# Finance Planner agent instructions

These instructions apply to this repository and its packaged runtime. Use Python 3.11 or later for calculations. Keep financial records, source files, requests, and generated reports outside the Git checkout and within the authorized workspace or private Drive folder. Commit only source code, documentation, and synthetic examples.

## Route each request

| Request | Read first | Completion evidence |
| --- | --- | --- |
| Set up a new instance | [Installation](docs/FORK_INSTALL.md) | Instance ID, revision, planning period, and validation status |
| Read an existing instance | [Operations](docs/AGENT_OPERATIONS.md) | Answer based on a verified revision |
| Change records | [Operations](docs/AGENT_OPERATIONS.md) and [Action contract](docs/FORK_ACTIONS.md) | Checked working revision and verified publication if requested |
| Publish or restore | [Drive protocol](docs/FORK_PUBLISH.md) | Verified readback of the active pointer and referenced files |
| Reconcile a month | [Month-end workflow](docs/CLOSING.md) | Review report or approved changes and resulting revision |

Identify the requested instance first. Ask for the local database path or explicit private Drive folder when it is missing. Derive person assignments, accounts, categories, and rules from the verified instance and the current request. Ask for missing financial inputs. Use zero only when it is an actual value.

For read-only requests, query and calculate without publishing. For writes, use a separate working copy and check each action preview against the expected revision. Give amounts and reports only in the authorized context. The planner calculates planned contributions and does not execute payments.

When changing the repository, verify relative links, keep `PORTABLE` in sync with files required by the runtime, and run changed examples with synthetic data. Keep the main README focused on the human workflow. Put technical instructions in `AGENTS.md`, `docs/`, or the skill.
