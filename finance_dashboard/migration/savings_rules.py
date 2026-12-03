"""Dated ETF rules stored in SQLite; exact calculation and interval replacement."""
from copy import deepcopy
from fractions import Fraction as F
import json
import re
from monthly_actions import horizon, money, owners

def amount(period,income):
    if period.get('method')=='income_percentage':
        value=F(income)*F(period['income_percentage'])
        increment=F(period['rounding']['increment_eur'])
        if period['rounding']['method']!='floor' or increment<=0:raise ValueError('INVALID_SAVINGS_ROUNDING')
        rounded = (value // increment) * increment
        cap = period.get('cap_eur')
        return rounded if cap is None else min(max(F(0), rounded), F(cap))
    return F(period['monthly_amount_eur'])

def apply(periods,months,income,imported):
    result=dict(imported);seen=set()
    for p in periods:
        for m in months:
            if m<p['valid_from'] or (p['valid_to_exclusive'] and m>=p['valid_to_exclusive']):continue
            key=(p['owner'],m)
            if key in seen:raise ValueError('OVERLAPPING_SAVINGS_RULES')
            seen.add(key);result[key]=amount(p,income[key])
    return result

def liquidity_targets(periods, months):
    return {(p['owner'], month): p['liquidity'] for p in periods if 'liquidity' in p
            for month in months
            if p['valid_from'] <= month and (p['valid_to_exclusive'] is None or month < p['valid_to_exclusive'])}


def constrain_liquidity(savings, targets, rows, openings, observations):
    """Lower planned contributions in chronological order using exact owner flows."""
    savings = dict(savings)
    openings = {owner: F(value) for owner, value in openings.items()}
    diagnostics = {}
    for row in rows:
        month = row['month']
        for owner in ('person_a', 'person_b'):
            key = owner, month
            planned = savings[key]
            flow = F(row['totals'][owner]['remaining']['exact'])
            opening = openings.get(owner)
            target = targets.get(key)
            if target:
                limit = F(target['amount'])
                available = flow + planned
                mode = target['mode']
                if mode == 'minimum_bar':
                    available = None if opening is None else available + opening
                allowed = F(0) if available is None else max(F(0), F((100 * (available - limit)) // 1, 100))
                actual = min(planned, allowed)
                if actual < planned:
                    diagnostics[key] = {'code': 'UNKNOWN_BAR' if available is None else mode.upper(),
                                        'requested': str(planned), 'applied': str(actual)}
                    savings[key] = actual
                    flow += planned - actual
            observed = observations.get(key)
            if observed is not None:
                openings[owner] = F(observed)
            elif opening is not None:
                openings[owner] = opening + flow
    return savings, diagnostics


def replace_period(periods,new,insert=True):
    """New period wins; split old intervals and resume after a bounded override."""
    result=[];start=new['valid_from'];end=new['valid_to_exclusive'];limit=end or '9999-12-01'
    for p in periods:
        stop=p['valid_to_exclusive'] or '9999-12-01'
        if p['owner']!=new['owner'] or stop<=start or p['valid_from']>=limit:
            result.append(deepcopy(p));continue
        if p['valid_from']<start:result.append({**deepcopy(p),'valid_to_exclusive':start})
        if end and stop>end:result.append({**deepcopy(p),'valid_from':end})
    if insert:result.append(deepcopy(new))
    return sorted(result,key=lambda p:(p['owner'],p['valid_from']))

def mutate(db,action,v,E):
    if action!='savings.set_period':raise E('UNKNOWN_ACTION')
    common={'owner','valid_from','valid_to','method'}
    if common-set(v):raise E('MISSING_FIELDS')
    if v['owner'] not in owners(db):raise E('INVALID_OWNER')
    horizon(db,v['valid_from'],E)
    if v['valid_to'] is not None:
        horizon(db,v['valid_to'],E,end=True)
        if v['valid_to']<=v['valid_from']:raise E('INVALID_INTERVAL')
    p={'owner':v['owner'],'method':v['method'],'valid_from':v['valid_from'],'valid_to_exclusive':v['valid_to']}
    if v['method']=='fixed':
        if set(v)!=common|{'amount'}:raise E('INVALID_ACTION_VALUES')
        p['monthly_amount_eur']=money(v['amount'],E)
    elif v['method']=='income_percentage':
        required=common|{'income_percentage','rounding_increment'}
        if not required<=v.keys()<=required|{'cap','liquidity'}:raise E('INVALID_ACTION_VALUES')
        rate=v['income_percentage']
        if not isinstance(rate,str) or not re.fullmatch(r'(0|1)(\.[0-9]{1,6})?',rate) or not 0<=F(rate)<=1:raise E('INVALID_PERCENTAGE')
        increment=money(v['rounding_increment'],E)
        if F(increment)<=0:raise E('INVALID_SAVINGS_ROUNDING')
        p.update(income_percentage=rate,rounding={'method':'floor','increment_eur':increment})
        if 'cap' in v:
            p['cap_eur'] = money(v['cap'], E)
        if 'liquidity' in v:
            target = v['liquidity']
            if not isinstance(target, dict) or target.keys() != {'mode', 'amount'} or target['mode'] not in ('minimum_bar', 'monthly_surplus'):
                raise E('INVALID_LIQUIDITY_TARGET')
            p['liquidity'] = {'mode': target['mode'], 'amount': money(target['amount'], E)}

    else:raise E('INVALID_SAVINGS_METHOD')
    rules=json.loads(db.execute("SELECT value FROM rules WHERE id='confirmed'").fetchone()[0]);old=rules['confirmed_savings_periods']
    new=replace_period(old,p)
    if sorted(old,key=lambda p:(p['owner'],p['valid_from']))==new:raise E('NO_CHANGE')
    rules['confirmed_savings_periods']=new
    db.execute("UPDATE rules SET value=? WHERE id='confirmed'",(json.dumps(rules,ensure_ascii=False),))
    return {'periods':old},{'periods':new}
