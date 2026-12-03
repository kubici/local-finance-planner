"""Additive, revisioned planning assumptions; never modifies household records."""
import argparse
from contextlib import closing
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import tempfile
import uuid

DOMAINS = ('people', 'family', 'work', 'household', 'insurance', 'pension', 'tax')
DDL = '''
CREATE TABLE lt_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE lt_parameters(id TEXT PRIMARY KEY, domain TEXT NOT NULL, label TEXT NOT NULL,
 value_type TEXT NOT NULL, unit TEXT NOT NULL, choices_json TEXT NOT NULL);
CREATE TABLE lt_scenarios(id TEXT PRIMARY KEY, name TEXT NOT NULL, base_revision INTEGER NOT NULL,
 enabled INTEGER NOT NULL CHECK(enabled IN(0,1)), domains_json TEXT NOT NULL);
CREATE TABLE lt_periods(id TEXT PRIMARY KEY, parameter_id TEXT NOT NULL REFERENCES lt_parameters(id),
 owner TEXT NOT NULL, scenario_id TEXT REFERENCES lt_scenarios(id), valid_from TEXT NOT NULL,
 valid_to TEXT, value_json TEXT NOT NULL, certainty TEXT NOT NULL, origin TEXT NOT NULL,
 source TEXT NOT NULL, as_of TEXT NOT NULL, version INTEGER NOT NULL,
 CHECK(valid_to IS NULL OR valid_to>valid_from));
CREATE INDEX lt_period_lookup ON lt_periods(parameter_id,owner,scenario_id,valid_from);
CREATE TABLE lt_actions(request_id TEXT PRIMARY KEY, request_hash TEXT NOT NULL,
 revision INTEGER UNIQUE NOT NULL, created_at TEXT NOT NULL, reason TEXT NOT NULL,
 before_json TEXT NOT NULL, after_json TEXT NOT NULL, result_json TEXT NOT NULL);
'''
DEFAULTS = [
    ('income.monthly', 'work', 'Monthly net income', 'decimal', 'EUR/month'),
    ('income.annual_growth', 'work', 'Annual income growth', 'decimal', 'fraction/year'),
    ('variable.monthly', 'household', 'Monthly variable budget', 'decimal', 'EUR/month'),
    ('variable.annual_growth', 'household', 'Annual variable growth', 'decimal', 'fraction/year'),
    ('fixed.annual_growth', 'household', 'Annual recurring cost growth', 'decimal', 'fraction/year'),
    ('inflation.annual', 'household', 'Annual inflation', 'decimal', 'fraction/year'),
    ('etf.monthly', 'pension', 'Monthly ETF contribution override', 'decimal', 'EUR/month'),
    ('etf.opening', 'pension', 'ETF opening at projection start', 'decimal', 'EUR'),
    ('etf.annual_return', 'pension', 'ETF annual return after assumed costs/tax', 'decimal', 'fraction/year'),
    ('pension.monthly', 'pension', 'Monthly net pension income', 'decimal', 'EUR/month'),
    ('pension.start', 'pension', 'Pension start', 'month', 'month'),
]


class PlanningError(ValueError):
    pass


def dumps(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def connect(path, readonly=True):
    db = sqlite3.connect(Path(path).resolve().as_uri() + ('?mode=ro' if readonly else '?mode=rw'), uri=True)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db


def month(value):
    try:
        parsed = date.fromisoformat(value)
        if parsed.day != 1 or parsed.isoformat() != value or parsed.year == 9999:
            raise ValueError()
    except (TypeError, ValueError):
        raise PlanningError('INVALID_MONTH')
    return value


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}', value):
        raise PlanningError('INVALID_ID')
    return value


def text(value):
    if not isinstance(value, str) or not value.strip():
        raise PlanningError('NONEMPTY_TEXT_REQUIRED')
    return value.strip()


def base_revision(db):
    row = db.execute("SELECT value FROM metadata WHERE key='data_revision'").fetchone()
    if row is None:
        raise PlanningError('MISSING_BASE_REVISION')
    return int(row[0])


def installed(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='lt_meta'").fetchone():
        raise PlanningError('PLANNING_MIGRATION_REQUIRED')
    version = db.execute("SELECT value FROM lt_meta WHERE key='schema_version'").fetchone()
    if version is None or version[0] != '1':
        raise PlanningError('UNSUPPORTED_PLANNING_SCHEMA')


def revision(db):
    installed(db)
    return int(db.execute("SELECT value FROM lt_meta WHERE key='revision'").fetchone()[0])


def migrate(path):
    """Explicit additive migration of a local workspace copy, atomic and repeatable."""
    with closing(connect(path, False)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        meta = dict(db.execute('SELECT key,value FROM metadata'))
        if meta.get('workspace') != 'agent-actions-v1':
            raise PlanningError('WORKSPACE_REQUIRED')
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='lt_meta'").fetchone():
            installed(db)
            return {'schema_version': 1, 'revision': revision(db), 'migrated': False}
        for statement in DDL.split(';'):
            if statement.strip():
                db.execute(statement)
        db.executemany('INSERT INTO lt_meta VALUES(?,?)', [('schema_version', '1'), ('revision', '0')])
        db.executemany('INSERT INTO lt_parameters VALUES(?,?,?,?,?,?)', [(*p, '[]') for p in DEFAULTS])
        return {'schema_version': 1, 'revision': 0, 'base_revision': base_revision(db), 'migrated': True}


def snapshot(db):
    installed(db)
    extra = {}
    if db.execute("SELECT 1 FROM lt_meta WHERE key='modules_schema_version'").fetchone():
        import modules
        extra['module_catalog'] = modules.catalog(db)
    return {**extra, 'schema_version': 1, 'revision': revision(db), 'base_revision': base_revision(db),
            'parameters': [dict(r) for r in db.execute('SELECT * FROM lt_parameters ORDER BY id')],
            'scenarios': [dict(r) for r in db.execute('SELECT * FROM lt_scenarios ORDER BY id')],
            'periods': [dict(r) for r in db.execute('SELECT * FROM lt_periods ORDER BY parameter_id,owner,scenario_id,valid_from,id')]}


def describe(path):
    with closing(connect(path)) as db:
        data = snapshot(db)
        module_actions = {}
        if 'module_catalog' in data:
            import modules
            module_actions = modules.ACTIONS
        return {**data, 'domains': DOMAINS,
                'envelope': ['request_id', 'action', 'expected_revision', 'expected_base_revision', 'reason', 'values'],
                'actions': {**module_actions,
                    'parameter.define': {'required': ['id', 'domain', 'label', 'value_type', 'unit'], 'optional': ['choices']},
                    'assumption.set_period': {'required': ['parameter_id', 'owner', 'valid_from', 'valid_to', 'value', 'certainty', 'origin', 'source', 'as_of'], 'optional': ['scenario_id']},
                    'assumption.reset_period': {'required': ['parameter_id', 'owner', 'scenario_id', 'valid_from', 'valid_to']},
                    'scenario.create': {'required': ['id', 'name']},
                    'scenario.update': {'required': ['id', 'changes'], 'changes': ['name', 'enabled', 'domains']},
                    'scenario.rebase': {'required': ['id', 'base_revision']}},
                'note': 'Planning revision is independent of household data_revision; ends are exclusive.'}


def fields(values, required, optional=()):
    if set(values) - set(required) - set(optional):
        raise PlanningError('UNKNOWN_FIELDS')
    if set(required) - set(values):
        raise PlanningError('MISSING_FIELDS')


def definition(db, key):
    row = db.execute('SELECT * FROM lt_parameters WHERE id=?', (key,)).fetchone()
    if row is None:
        raise PlanningError('UNKNOWN_PARAMETER')
    return dict(row)


def validate_value(parameter, value):
    kind = parameter['value_type']
    if kind == 'decimal':
        if not isinstance(value, str) or not re.fullmatch(r'-?(0|[1-9][0-9]*)(\.[0-9]{1,8})?', value):
            raise PlanningError('INVALID_DECIMAL')
        try:
            number = Decimal(value)
        except InvalidOperation:
            raise PlanningError('INVALID_DECIMAL')
        if parameter['unit'] in ('EUR/month', 'EUR') and number < 0:
            raise PlanningError('NEGATIVE_AMOUNT')
        if parameter['unit'] == 'fraction/year' and number <= -1:
            raise PlanningError('INVALID_GROWTH_RATE')
        return format(number, 'f')
    if kind == 'boolean' and type(value) is bool:
        return value
    if kind == 'integer' and type(value) is int:
        return value
    if kind == 'month':
        return month(value)
    if kind == 'text':
        return text(value)
    if kind == 'choice' and isinstance(value, str) and value in json.loads(parameter['choices_json']):
        return value
    raise PlanningError('INVALID_PARAMETER_VALUE')


def scenario(db, sid, allow_stale=False):
    row = db.execute('SELECT * FROM lt_scenarios WHERE id=?', (sid,)).fetchone()
    if row is None:
        raise PlanningError('UNKNOWN_SCENARIO')
    if not allow_stale and row['enabled'] and row['base_revision'] != base_revision(db):
        raise PlanningError('STALE_SCENARIO_BASE')
    return dict(row)


def period_value(db, v):
    if v['certainty'] not in ('fact', 'assumption', 'regulatory', 'contract'):
        raise PlanningError('INVALID_CERTAINTY')
    try:
        if date.fromisoformat(v['as_of']).isoformat() != v['as_of']:
            raise ValueError()
    except (TypeError, ValueError):
        raise PlanningError('INVALID_AS_OF')
    return {'value_json': dumps(validate_value(definition(db, v['parameter_id']), v['value'])),
           'certainty': v['certainty'], 'origin': text(v['origin']), 'source': text(v['source']), 'as_of': v['as_of']}


def _replace_period(db, values, new, rev, table='lt_periods', layer='scenario_id'):
    if (table, layer) not in {('lt_periods', 'scenario_id'), ('lt_module_periods', 'module_id')}:
        raise PlanningError('INVALID_PERIOD_TABLE')
    start, end = month(values['valid_from']), values['valid_to']
    if end is not None:
        month(end)
        if end <= start:
            raise PlanningError('INVALID_INTERVAL')
    key, owner, sid = values['parameter_id'], identifier(values['owner']), values.get(layer)
    definition(db, key)
    if layer == 'scenario_id' and sid is not None:
        scenario(db, sid)
    old = [dict(r) for r in db.execute('SELECT * FROM '+table+' WHERE parameter_id=? AND owner=? AND '+layer+' IS ?', (key, owner, sid))]
    for row in old:
        stop = row['valid_to'] or '9999-12-01'
        if row['valid_from'] >= (end or '9999-12-01') or stop <= start:
            continue
        db.execute('DELETE FROM '+table+' WHERE id=?', (row['id'],))
        for left, right in [(row['valid_from'], start) if row['valid_from'] < start else (None, None),
                            (end, row['valid_to']) if end is not None and stop > end else (None, None)]:
            if left is not None:
                part = {**row, 'id': uuid.uuid4().hex, 'valid_from': left, 'valid_to': right, 'version': rev}
                _insert_period(db, part, table, layer)
    if new is not None:
        _insert_period(db, {'id': uuid.uuid4().hex, 'parameter_id': key, 'owner': owner, layer: sid,
                            'valid_from': start, 'valid_to': end, 'version': rev, **new}, table, layer)


def _insert_period(db, row, table='lt_periods', layer='scenario_id'):
    keys = ['id', 'parameter_id', 'owner', layer, 'valid_from', 'valid_to', 'value_json', 'certainty', 'origin', 'source', 'as_of', 'version']
    db.execute('INSERT INTO '+table+' VALUES(' + ','.join('?' for _ in keys) + ')', [row[k] for k in keys])


def mutate(db, action, v, rev):
    if action.startswith(('project.', 'module.', 'alternative.', 'selection.')):
        import modules
        return modules.mutate(db, action, v, rev)
    if action == 'parameter.define':
        fields(v, ['id', 'domain', 'label', 'value_type', 'unit'], ['choices'])
        identifier(v['id'])
        if v['domain'] not in DOMAINS or v['value_type'] not in ('decimal', 'boolean', 'integer', 'month', 'text', 'choice'):
            raise PlanningError('INVALID_PARAMETER_DEFINITION')
        choices = v.get('choices', [])
        if not isinstance(choices, list) or any(not isinstance(c, str) or not c.strip() for c in choices) or len(set(choices)) != len(choices):
            raise PlanningError('INVALID_CHOICES')
        if (v['value_type'] == 'choice') != bool(choices):
            raise PlanningError('CHOICES_REQUIRED_ONLY_FOR_CHOICE')
        if db.execute('SELECT 1 FROM lt_parameters WHERE id=?', (v['id'],)).fetchone():
            raise PlanningError('PARAMETER_ALREADY_DEFINED')
        db.execute('INSERT INTO lt_parameters VALUES(?,?,?,?,?,?)', (v['id'], v['domain'], text(v['label']), v['value_type'], text(v['unit']), dumps(choices)))
    elif action in ('assumption.set_period', 'assumption.reset_period'):
        common = ['parameter_id', 'owner', 'valid_from', 'valid_to']
        if action.endswith('reset_period'):
            fields(v, common + ['scenario_id'])
            if v['scenario_id'] is None:
                raise PlanningError('RESET_REQUIRES_SCENARIO')
            new = None
        else:
            fields(v, common + ['value', 'certainty', 'origin', 'source', 'as_of'], ['scenario_id'])
            new = period_value(db, v)
        _replace_period(db, v, new, rev)
    elif action == 'scenario.create':
        fields(v, ['id', 'name'])
        identifier(v['id'])
        if db.execute('SELECT 1 FROM lt_scenarios WHERE id=?', (v['id'],)).fetchone():
            raise PlanningError('SCENARIO_ALREADY_EXISTS')
        db.execute('INSERT INTO lt_scenarios VALUES(?,?,?,1,?)', (v['id'], text(v['name']), base_revision(db), '{}'))
    elif action == 'scenario.update':
        fields(v, ['id', 'changes'])
        current = scenario(db, v['id'], True)
        changes = v['changes']
        if not isinstance(changes, dict) or not changes or set(changes) - {'name', 'enabled', 'domains'}:
            raise PlanningError('INVALID_CHANGES')
        if current['base_revision'] != base_revision(db) and changes.get('enabled', bool(current['enabled'])) is not False:
            raise PlanningError('STALE_SCENARIO_BASE')
        if 'name' in changes:
            current['name'] = text(changes['name'])
        if 'enabled' in changes:
            if type(changes['enabled']) is not bool:
                raise PlanningError('INVALID_ENABLED')
            current['enabled'] = int(changes['enabled'])
        if 'domains' in changes:
            flags = changes['domains']
            if not isinstance(flags, dict) or set(flags) - set(DOMAINS) or any(type(x) is not bool for x in flags.values()):
                raise PlanningError('INVALID_DOMAIN_FLAGS')
            current['domains_json'] = dumps(flags)
        db.execute('UPDATE lt_scenarios SET name=?,enabled=?,domains_json=? WHERE id=?', (current['name'], current['enabled'], current['domains_json'], v['id']))
    elif action == 'scenario.rebase':
        fields(v, ['id', 'base_revision'])
        scenario(db, v['id'], True)
        if type(v['base_revision']) is not int or v['base_revision'] != base_revision(db):
            raise PlanningError('BASE_REVISION_CONFLICT')
        db.execute('UPDATE lt_scenarios SET base_revision=? WHERE id=?', (v['base_revision'], v['id']))
    else:
        raise PlanningError('UNKNOWN_ACTION')


def execute(path, request, preview=False):
    required = {'request_id', 'action', 'expected_revision', 'expected_base_revision', 'reason', 'values'}
    if not isinstance(request, dict) or set(request) != required:
        raise PlanningError('INVALID_REQUEST_ENVELOPE')
    for key in ('request_id', 'action', 'reason'):
        text(request[key])
    if type(request['expected_revision']) is not int or type(request['expected_base_revision']) is not int or not isinstance(request['values'], dict):
        raise PlanningError('INVALID_REQUEST_TYPES')
    if preview:
        with tempfile.TemporaryDirectory() as td:
            copy = Path(td) / 'preview.sqlite'
            with closing(connect(path)) as src, closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
            result = execute(copy, request)
            return {**result, 'preview': True, 'committed': False}
    digest = hashlib.sha256(dumps(request).encode()).hexdigest()
    with closing(connect(path, False)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        installed(db)
        prior = db.execute('SELECT * FROM lt_actions WHERE request_id=?', (request['request_id'],)).fetchone()
        if prior:
            if prior['request_hash'] != digest:
                raise PlanningError('REQUEST_ID_CONFLICT')
            return {**json.loads(prior['result_json']), 'replayed': True}
        if revision(db) != request['expected_revision']:
            raise PlanningError('REVISION_CONFLICT')
        if base_revision(db) != request['expected_base_revision']:
            raise PlanningError('BASE_REVISION_CONFLICT')
        before = snapshot(db)
        rev = before['revision'] + 1
        mutate(db, request['action'], request['values'], rev)
        db.execute("UPDATE lt_meta SET value=? WHERE key='revision'", (str(rev),))
        after = snapshot(db)
        if db.execute('PRAGMA foreign_key_check').fetchall():
            raise PlanningError('FOREIGN_KEY_VIOLATION')
        result = {'preview': False, 'committed': True, 'revision': rev, 'base_revision': base_revision(db),
                  'request_id': request['request_id'], 'before': before, 'after': after}
        db.execute('INSERT INTO lt_actions VALUES(?,?,?,?,?,?,?,?)', (request['request_id'], digest, rev, datetime.now(timezone.utc).isoformat(), request['reason'], dumps(before), dumps(after), dumps(result)))
        return result


def resolve(db, key, owner, at, scenario_id=None):
    """Return value and complete provenance; no guessed default for missing inputs."""
    month(at)
    parameter = definition(db, key)
    sid = None
    if scenario_id is not None:
        s = scenario(db, scenario_id)
        if s['enabled'] and json.loads(s['domains_json']).get(parameter['domain'], True):
            sid = scenario_id
    for layer in ([sid, None] if sid is not None else [None]):
        rows = db.execute('SELECT * FROM lt_periods WHERE parameter_id=? AND owner=? AND scenario_id IS ? AND valid_from<=? AND (valid_to IS NULL OR ?<valid_to)', (key, owner, layer, at, at)).fetchall()
        if len(rows) > 1:
            raise PlanningError('OVERLAPPING_ASSUMPTIONS')
        if rows:
            row = dict(rows[0])
            return {**row, 'value': validate_value(parameter, json.loads(row['value_json'])), 'layer': 'scenario' if layer else 'central', 'unit': parameter['unit']}
    raise PlanningError('MISSING_ASSUMPTION: ' + key + '/' + owner + '/' + at)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['migrate', 'describe', 'apply'])
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--request', type=Path)
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    if args.command == 'apply' and args.request is None:
        parser.error('--request required')
    result = migrate(args.db) if args.command == 'migrate' else describe(args.db) if args.command == 'describe' else execute(args.db, json.loads(args.request.read_text()), args.preview)
    print(dumps(result))


if __name__ == '__main__':
    main()
