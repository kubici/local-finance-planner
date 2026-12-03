"""Dated variable budgets stored in the workspace's confirmed rules."""
from fractions import Fraction
import json
import re

from monthly_actions import horizon, money, owners
from savings_rules import replace_period

HOUSEHOLD = 'household'
RULE_KEY = 'variable_budget_periods'


def resolve(rules, months, imported, freeze=False):
    household = dict(imported)
    for period in rules['confirmed_variable_budget_periods']:
        for month in months:
            if active(period, month):
                household[month] = Fraction(period['household_monthly_eur'])
    if freeze:
        from legacy_profile import BUDGET_FREEZE_START, BUDGET_FREEZE_REFERENCE
        for month in months:
            if month >= BUDGET_FREEZE_START:
                household[month] = household[BUDGET_FREEZE_REFERENCE]

    additional = {}
    for period in rules.get(RULE_KEY, []):
        budget_id = period['owner']
        for month in months:
            if not active(period, month):
                continue
            if budget_id == HOUSEHOLD:
                if period['amount'] is None:
                    source_month = BUDGET_FREEZE_REFERENCE if freeze and month >= BUDGET_FREEZE_START else month
                    household[month] = imported[source_month]
                else:
                    household[month] = Fraction(period['amount'])
            elif period['included']:
                key = (budget_id, period['allocation'], period['account'], period['project'])
                additional.setdefault(key, {})[month] = Fraction(period['amount'])
    return household, additional


def active(period, month):
    end = period['valid_to_exclusive']
    return period['valid_from'] <= month and (end is None or month < end)


def mutate(db, action, values, error):
    common = {'budget_id', 'valid_from', 'valid_to'}
    if not common <= values.keys():
        raise error('MISSING_FIELDS')
    budget_id = values['budget_id']
    if not isinstance(budget_id, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', budget_id):
        raise error('INVALID_BUDGET_ID')
    start, end = values['valid_from'], values['valid_to']
    horizon(db, start, error)
    if end is not None:
        horizon(db, end, error, end=True)
        if end <= start:
            raise error('INVALID_INTERVAL')

    rules = json.loads(db.execute("SELECT value FROM rules WHERE id='confirmed'").fetchone()[0])
    old = rules.get(RULE_KEY, [])
    period = {'owner': budget_id, 'valid_from': start, 'valid_to_exclusive': end}
    if action == 'budget.reset_period' and values.keys() == common:
        period['amount'] = None
        new = replace_period(old, period, insert=budget_id == HOUSEHOLD)
    elif action == 'budget.set_period':
        if budget_id == HOUSEHOLD:
            if values.keys() != common | {'amount', 'unit'} or values['unit'] not in ('household_total', 'per_person'):
                raise error('INVALID_BUDGET_UNIT')
            amount = Fraction(money(values['amount'], error))
            if values['unit'] == 'per_person':
                amount *= len(owners(db))
            period['amount'] = str(amount)
        else:
            required = common | {'amount', 'unit', 'allocation', 'account', 'included'}
            if not required <= values.keys() <= required | {'project'}:
                raise error('INVALID_ACTION_VALUES')
            allocation = values['allocation']
            if allocation not in ['equal', *owners(db)]:
                raise error('INVALID_ALLOCATION')
            if values['unit'] != ('household_total' if allocation == 'equal' else 'per_person'):
                raise error('INVALID_BUDGET_UNIT')
            account, project = values['account'], values.get('project')
            if account is not None:
                if not isinstance(account, str):
                    raise error('INVALID_BUDGET_TARGET')
                target = db.execute('SELECT account_type FROM accounts WHERE id=?', (account,)).fetchone()
                if target is None or target[0] not in ('space', 'joint_bank_account'):
                    raise error('INVALID_BUDGET_TARGET')
                if allocation != 'equal' and target[0] == 'joint_bank_account':
                    raise error('PERSONAL_BUDGET_JOINT_TARGET')
            if project is not None and (not isinstance(project, str) or not project.strip()):
                raise error('INVALID_PROJECT')
            if type(values['included']) is not bool:
                raise error('INVALID_INCLUDED')
            period.update(amount=money(values['amount'], error), allocation=allocation,
                          account=account, project=project, included=values['included'])
        new = replace_period(old, period)
    else:
        raise error('INVALID_ACTION_VALUES')
    if new == old:
        raise error('NO_CHANGE')
    rules[RULE_KEY] = new
    db.execute("UPDATE rules SET value=? WHERE id='confirmed'", (json.dumps(rules, ensure_ascii=False),))
    return {'periods': old}, {'periods': new}
