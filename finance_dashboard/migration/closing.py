"""Read-only, local transaction matching and explicitly approved close batches."""
import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile

from actions import ActionError, connect, execute, meta, plans
from monthly_actions import month, money

REPORT_FORMAT = 'finance-close-v1'
CATEGORIES = {'unknown', 'transfer', 'card_settlement', 'reimbursement', 'capital_shift',
              'variable_expense', 'fixed_expense', 'one_off', 'income'}
HISTORICAL_ACTIONS = {'income.set', 'bar.set_ist', 'bar.clear_ist', 'month.record'}
FUTURE_ACTIONS = {'income.set_period', 'budget.set_period', 'budget.reset_period', 'savings.set_period',
                  'fixed.change', 'fixed.end'}
POSITION_ACTIONS = {'fixed.create', 'large.create', 'large.update', 'large.set_included'}


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read_source(spec, root):
    raw = (root / spec['path']).read_bytes()
    source = {'id': spec['id'], 'sha256': sha(raw), 'account': spec['account']}
    columns = spec['columns']
    reader = csv.DictReader(io.StringIO(raw.decode(spec.get('encoding', 'utf-8-sig')), newline=''),
                            delimiter=spec.get('delimiter', ','))
    if len(set(reader.fieldnames or [])) != len(reader.fieldnames or []) or not set(columns.values()) <= set(reader.fieldnames or []):
        raise ActionError('INVALID_CSV_COLUMNS')
    if not {'date', 'amount'} <= columns.keys():
        raise ActionError('MISSING_CSV_MAPPING')
    rows = []
    for line, row in enumerate(reader, 2):
        def field(name, default=''):
            return (row.get(columns.get(name)) or default).strip()

        try:
            if None in row or any(value is None for value in row.values()):
                raise ActionError('INVALID_CSV_ROW_WIDTH')
            booking = datetime.strptime(field('date'), spec.get('date_format', '%Y-%m-%d')).date()
            amount = field('amount')
            if spec.get('group_separator'):
                amount = amount.replace(spec['group_separator'], '')
            if spec.get('decimal_separator', '.') == ',':
                amount = amount.replace(',', '.')
            amount = money(amount, ActionError, signed=True)
            currency = field('currency', spec.get('currency', 'EUR')).upper()
            category = spec.get('categories', {}).get(field('category'), 'unknown')
            if not re.fullmatch('[A-Z]{3}', currency) or category not in CATEGORIES:
                raise ActionError('INVALID_TRANSACTION_TYPE')
        except ValueError as exc:
            raise ActionError(f'INVALID_TRANSACTION_ROW: {source["id"]}:{line}') from exc
        rows.append({'booking_date': booking.isoformat(), 'month': booking.replace(day=1).isoformat(),
                     'amount': amount, 'currency': currency, 'account': source['account'],
                     'reference': field('reference'), 'external_id': field('external_id'),
                     'category': category, 'source': source['id'], 'line': line})
    return source, rows


def stage(sources, root):
    inventory, groups = {}, defaultdict(list)
    for spec in sources:
        source, rows = read_source(spec, root)
        if source['id'] in inventory and inventory[source['id']] != source:
            raise ActionError('CONFLICTING_SOURCE_ID')
        if source['id'] in inventory:
            continue
        inventory[source['id']] = source
        for row in rows:
            identity = ('id', row['account'], row['external_id']) if row['external_id'] else (
                'fingerprint', *(row[k] for k in ('account', 'booking_date', 'amount', 'currency', 'reference')))
            groups[identity].append(row)

    transactions = []
    conflicts = []
    for identity, rows in sorted(groups.items()):
        fingerprint = sha(encoded(identity))
        origins = sorted([{'source': r['source'], 'line': r['line']} for r in rows], key=lambda r: (r['source'], r['line']))
        fields = set(rows[0]) - {'source', 'line'}
        candidate = {k: rows[0][k] for k in fields}
        if any(any(r[k] != candidate[k] for k in fields) for r in rows):
            conflicts.append({'id': fingerprint, 'reason': 'conflicting_export_values',
                              'candidates': sorted(rows, key=lambda r: (r['source'], r['line']))})
            continue
        counts = Counter(r['source'] for r in rows)
        multiplicity = 1 if identity[0] == 'id' else max(counts.values())
        ambiguous = identity[0] == 'fingerprint' and len(counts) > 1
        for i in range(multiplicity):
            transactions.append({**candidate, 'id': f'{fingerprint}:{i+1}', 'origins': origins,
                                 'possible_overlap': ambiguous})
    return list(sorted(inventory.values(), key=lambda s: s['id'])), transactions, conflicts


def transfer_candidates(rows):
    by_amount = defaultdict(list)
    for row in rows:
        by_amount[(row['currency'], Decimal(row['amount']))].append(row)
    result = {}
    for row in rows:
        if row['category'] not in {'unknown', 'transfer', 'card_settlement'} or Decimal(row['amount']) == 0:
            continue
        booked = date.fromisoformat(row['booking_date'])
        matches = [peer['id'] for peer in by_amount[row['currency'], -Decimal(row['amount'])]
                   if peer['account'] != row['account']
                   and peer['category'] in {'unknown', 'transfer', 'card_settlement'}
                   and abs((date.fromisoformat(peer['booking_date']) - booked).days) <= 3]
        if matches:
            result[row['id']] = sorted(matches)
    return result


def plan_candidates(plan):
    result = defaultdict(list)
    for row in plan['scopes']['household']['rows']:
        for position, amount in row['entries']:
            descriptor = plan['positions'][position]
            kind = descriptor['group']
            if kind not in {'Income', 'Recurring costs', 'Large expense', 'Asset reallocation'}:
                continue
            signed = Decimal(amount) * (-1 if kind in {'Recurring costs', 'Large expense'} else 1)
            result[(row['month'], signed)].append({'position': position, 'name': descriptor['name'],
                                                   'group': kind, 'account': descriptor['account'],
                                                   'service_month': row['month']})
    return result


def report(db, config, directory):
    start, end = config['start'], config['end']
    month(start, ActionError)
    month(end, ActionError)
    if start >= end:
        raise ActionError('INVALID_CLOSE_INTERVAL')
    inventory, rows, conflicts = stage(config['sources'], directory)
    with tempfile.TemporaryDirectory() as work:
        import sqlite3
        snapshot = Path(work) / 'close.sqlite'
        with connect(db, True) as source, sqlite3.connect(snapshot) as copy:
            source.backup(copy)
        scenario_plans = plans(snapshot)
    basis = scenario_plans['Basis']
    candidates = plan_candidates(basis)
    transfers = transfer_candidates(rows)
    reimbursements = defaultdict(list)
    for row in rows:
        if Decimal(row['amount']) < 0:
            reimbursements[row['currency'], -Decimal(row['amount'])].append(row)
    closed_rows = []
    for row in rows:
        booking = row['month']
        if not start <= booking < end:
            continue
        peer_ids = transfers.get(row['id'], [])
        amount = Decimal(row['amount'])
        possible = []
        if row['currency'] == 'EUR' and row['category'] not in {'transfer', 'card_settlement', 'variable_expense'}:
            booked = date.fromisoformat(booking)
            near_months = {booking, (booked - timedelta(days=1)).replace(day=1).isoformat()}
            for service in sorted(near_months):
                possible.extend(candidates.get((service, amount), []))
        reimbursement_ids = []
        if row['category'] == 'reimbursement' and amount > 0:
            booked = date.fromisoformat(row['booking_date'])
            reimbursement_ids = [r['id'] for r in reimbursements[row['currency'], amount]
                                 if 0 <= (booked-date.fromisoformat(r['booking_date'])).days <= 90]
        classification = row['category']
        if classification == 'unknown' and peer_ids:
            classification = 'possible_internal_transfer'
        closed_rows.append({**row, 'classification': classification,
                            'transfer_candidates': peer_ids, 'plan_candidates': possible,
                            'reimbursement_candidates': reimbursement_ids, 'review': 'unconfirmed'})
    differences = {}
    for scenario, plan in scenario_plans.items():
        differences[scenario] = {scope: [{'month': r['month'], 'soll': r['soll'], 'ist': r['ist'],
                                         'deviation': r['deviation'],
                                         'note': 'Actual is an aggregate anchor; transaction inclusion needs confirmation.'}
                                        for r in scope_data['rows'] if start <= r['month'] < end]
                                 for scope, scope_data in plan['scopes'].items()}
    return {'format': REPORT_FORMAT, 'revision': basis['revision'], 'source_sha256': basis['source_sha256'],
            'start': start, 'end_exclusive': end, 'sources': inventory, 'transactions': closed_rows,
            'source_conflicts': conflicts, 'scenario_bar_differences': differences}


def mutate_batch(db, values, mutate, error):
    if not {'report_sha256', 'changes'} <= values.keys() <= {'report_sha256', 'changes', 'transaction_decisions'} or not isinstance(values['report_sha256'], str) or not re.fullmatch('[a-f0-9]{64}', values['report_sha256']):
        raise error('INVALID_CLOSE_BATCH')
    changes = values['changes']
    if not isinstance(changes, list) or not changes:
        raise error('EMPTY_CLOSE_BATCH')
    before, after = [], []
    allowed = {'historical': HISTORICAL_ACTIONS | POSITION_ACTIONS, 'future': FUTURE_ACTIONS | POSITION_ACTIONS}
    decisions = values.get('transaction_decisions', {})
    validate_decisions(decisions)
    for change in changes:
        if not isinstance(change, dict) or change.keys() != {'action', 'values', 'reason', 'phase'} or not isinstance(change['values'], dict):
            raise error('INVALID_CLOSE_CHANGE')
        action, reason = change['action'], change['reason']
        if not isinstance(action, str) or not isinstance(reason, str) or not reason.strip():
            raise error('INVALID_CLOSE_CHANGE')
        phase = change['phase']
        if not isinstance(phase, str) or phase not in allowed or action not in allowed[phase]:
            raise error('INVALID_CLOSE_ACTION_PHASE')
        old, new = mutate(db, action, change['values'])
        details = {'action': action, 'reason': reason, 'phase': change['phase']}
        before.append({**details, 'record': old})
        after.append({**details, 'record': new})
    audit = {'report_sha256': values['report_sha256'], 'transaction_decisions': decisions}
    return {**audit, 'changes': before}, {**audit, 'changes': after}


def validate_decisions(decisions):
    if not isinstance(decisions, dict):
        raise ActionError('INVALID_CLOSE_DECISION')
    for decision in decisions.values():
        if not isinstance(decision, dict) or decision.keys() != {'already_in_ist', 'note'} \
           or type(decision['already_in_ist']) is not bool or not isinstance(decision['note'], str) or not decision['note'].strip():
            raise ActionError('INVALID_CLOSE_DECISION')


def approved_request(archive, approval):
    if archive.get('format') != REPORT_FORMAT or approval.get('report_sha256') != sha(encoded(archive)):
        raise ActionError('CLOSE_REPORT_HASH_MISMATCH')
    if approval.get('confirmed') is not True:
        raise ActionError('CLOSE_CONFIRMATION_REQUIRED')
    if not isinstance(approval.get('changes'), list):
        raise ActionError('INVALID_CLOSE_BATCH')
    decisions = approval.get('transaction_decisions', {})
    known = {r['id'] for r in archive['transactions']}
    if not isinstance(decisions, dict) or set(decisions) - known:
        raise ActionError('UNKNOWN_CLOSE_TRANSACTION')
    validate_decisions(decisions)
    for change in approval['changes']:
        if not isinstance(change, dict) or not isinstance(change.get('values'), dict):
            raise ActionError('INVALID_CLOSE_CHANGE')
        values = change['values']
        when = values.get('month') or values.get('valid_from') or values.get('effective_from') or (values.get('changes') or {}).get('month')
        if when:
            month(when, ActionError)
            if change.get('phase') == 'historical' and not archive['start'] <= when < archive['end_exclusive']:
                raise ActionError('HISTORICAL_CHANGE_OUTSIDE_CLOSE')
            if change.get('phase') == 'future' and when < archive['end_exclusive']:
                raise ActionError('FUTURE_CHANGE_OVERLAPS_CLOSE')
    return {'request_id': approval['request_id'], 'action': 'close.apply', 'expected_revision': archive['revision'],
            'reason': approval['reason'], 'values': {'report_sha256': approval['report_sha256'], 'changes': approval['changes'], 'transaction_decisions': decisions}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True)
    commands = parser.add_subparsers(dest='command', required=True)
    staged = commands.add_parser('stage')
    staged.add_argument('--config', type=Path, required=True)
    staged.add_argument('--output', type=Path, required=True)
    apply = commands.add_parser('apply')
    apply.add_argument('--report', type=Path, required=True)
    apply.add_argument('--approval', type=Path, required=True)
    apply.add_argument('--commit', action='store_true')
    args = parser.parse_args()
    if args.command == 'stage':
        archive = report(args.db, json.loads(args.config.read_text()), args.config.parent)
        with args.output.open('xb') as file:
            file.write(encoded(archive))
        print(json.dumps({'revision': archive['revision'], 'report_sha256': sha(encoded(archive)),
                          'candidates': len(archive['transactions']), 'conflicts': len(archive['source_conflicts'])}))
    else:
        archive = json.loads(args.report.read_text())
        approval = json.loads(args.approval.read_text())
        with connect(args.db, True) as db:
            if meta(db)['source_sha256'] != archive['source_sha256']:
                raise ActionError('CLOSE_REPORT_SOURCE_MISMATCH')
        print(json.dumps(execute(args.db, approved_request(archive, approval), preview=not args.commit),
                         ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        raise SystemExit(str(exc))
