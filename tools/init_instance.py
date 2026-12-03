"""Create a workspace from the schema and optional user-owned setup values."""
import argparse
from contextlib import closing
from datetime import date
import json
from pathlib import Path
import re
import sqlite3
import sys
import uuid

MIGRATION = Path(__file__).resolve().parents[1] / 'finance_dashboard/migration'
sys.path.insert(0, str(MIGRATION))
from actions import ActionError, DDL, mutate_action
from monthly_actions import money
from runtime import core


def strings(values):
    return isinstance(values, list) and all(isinstance(v, str) and v.strip() for v in values)


def create(output, start, until, config=None):
    if not core.months(start, until):
        raise ValueError('INVALID_HORIZON')
    config = {} if config is None else config
    if not isinstance(config, dict) or config.keys() - {'categories', 'accounts', 'openings', 'actions'}:
        raise ValueError('INVALID_SETUP_CONFIG')
    categories = config.get('categories', ['Household'])
    if not strings(categories) or len(set(categories)) != len(categories):
        raise ValueError('INVALID_CATEGORIES')
    accounts = config.get('accounts', [])
    if not isinstance(accounts, list):
        raise ValueError('INVALID_ACCOUNTS')
    for account in accounts:
        if not isinstance(account, dict) or not {'id', 'name'} <= account.keys() <= {
            'id', 'name', 'institution', 'account_type', 'ownership'
        } or not strings(list(account.values())):
            raise ValueError('INVALID_ACCOUNT')
        if account.get('ownership', 'household') not in ('household', 'person_a', 'person_b'):
            raise ValueError('INVALID_ACCOUNT_OWNERSHIP')
    openings = config.get('openings', {})
    if not isinstance(openings, dict) or openings.keys() - {'household', 'person_a', 'person_b'}:
        raise ValueError('INVALID_OPENINGS')
    opening_rows = [(scope, money(value, ActionError, signed=True)) for scope, value in openings.items()]
    commands = config.get('actions', [])
    if not isinstance(commands, list):
        raise ValueError('INVALID_SETUP_ACTIONS')

    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    instance_id = uuid.uuid4().hex
    # Reserve the path exclusively before SQLite opens it.
    with output.open('xb'):
        pass
    try:
        with closing(sqlite3.connect(output)) as db:
            db.row_factory = sqlite3.Row
            db.execute('PRAGMA foreign_keys=ON')
            db.executescript((MIGRATION / 'schema.sql').read_text(encoding='utf-8') + DDL)
            db.executemany('INSERT INTO metadata VALUES (?, ?)', {
                'instance_id': instance_id,
                'workspace': 'agent-actions-v1',
                'data_origin': 'portable-v1',
                'source_sha256': '0' * 64,
                'data_revision': '1',
                'horizon_start': start,
                'current_month': start,
                'horizon_until': until,
                'categories': json.dumps(categories),
            }.items())
            db.executemany('INSERT INTO rules VALUES (?, ?)', {
                'original_plan': '{"scopes": {}}',
                'confirmed': '{"confirmed_savings_periods": [], "confirmed_variable_budget_periods": []}',
            }.items())
            for account in accounts:
                db.execute('INSERT INTO accounts VALUES (?, ?, ?, ?, ?)', (
                    account['id'], account['name'], account.get('institution'),
                    account.get('account_type'), account.get('ownership', 'household'),
                ))
            db.executemany('INSERT INTO openings VALUES (?, ?)', opening_rows)
            for request in commands:
                if not isinstance(request, dict) or request.keys() != {'action', 'values'}:
                    raise ValueError('INVALID_SETUP_ACTION')
                if not isinstance(request['action'], str) or not isinstance(request['values'], dict):
                    raise ValueError('INVALID_SETUP_ACTION')
                mutate_action(db, request['action'], request['values'])
            db.commit()
    except Exception:
        output.unlink(missing_ok=True)
        raise
    return {'instance_id': instance_id, 'revision': 1, 'database': str(output.resolve())}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--start', default=date.today().replace(day=1).isoformat())
    parser.add_argument('--until', required=True, help='Exclusive end month, YYYY-MM-01')
    parser.add_argument('--config', type=Path)
    args = parser.parse_args()
    settings = None if args.config is None else json.loads(args.config.read_text(encoding='utf-8'))
    print(json.dumps(create(args.db, args.start, args.until, settings), indent=2))
