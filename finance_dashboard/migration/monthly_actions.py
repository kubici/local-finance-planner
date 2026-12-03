"""Manual monthly income and Balance observations, not a bank/payment ledger."""
from datetime import date
from decimal import Decimal
import re


def month(m,E):
    try:
        d=date.fromisoformat(m)
        if d.day!=1 or d.isoformat()!=m:raise ValueError()
    except (TypeError,ValueError):raise E('INVALID_MONTH')


def money(v,E,signed=False):
    pattern=r'-?(0|[1-9][0-9]*)(\.[0-9]{1,2})?' if signed else r'(0|[1-9][0-9]*)(\.[0-9]{1,2})?'
    if not isinstance(v,str) or not re.fullmatch(pattern,v):raise E('INVALID_AMOUNT')
    value=Decimal(v)
    return '0.00' if value==0 else format(value,'.2f')


def horizon(db,m,E,end=False):
    month(m,E);meta=dict(db.execute('SELECT key,value FROM metadata'))
    if not meta['horizon_start']<=m<meta['horizon_until'] and not(end and m==meta['horizon_until']):raise E('OUTSIDE_VALIDATED_HORIZON')


def owners(db):
    origin = db.execute("SELECT value FROM metadata WHERE key='data_origin'").fetchone()
    if origin and origin[0] == 'portable-v1':
        return ['person_a', 'person_b']
    return [r[0] for r in db.execute("SELECT DISTINCT owner FROM monthly_inputs WHERE role='income' ORDER BY owner")]
def scopes(db):return [r[0] for r in db.execute('SELECT scope FROM openings ORDER BY scope')]


def read_income(db,owner,m):
    r=db.execute("SELECT amount FROM monthly_inputs WHERE owner=? AND role='income' AND month=?",(owner,m)).fetchone()
    return r[0] if r else None


def read_ist(db,scope,m):
    r=db.execute('SELECT amount FROM observations WHERE scope=? AND month=?',(scope,m)).fetchone()
    return r[0] if r else None


def put_income(db,owner,m,value):db.execute("INSERT OR REPLACE INTO monthly_inputs VALUES(?,'income',?,?)",(owner,m,value))
def put_ist(db,scope,m,value):db.execute('INSERT OR REPLACE INTO observations VALUES(?,?,?)',(scope,m,value))


def inspect(db,m,E):
    horizon(db,m,E)
    return {'month':m,'income':{owner:read_income(db,owner,m) for owner in owners(db)},
      'ist':{scope:read_ist(db,scope,m) for scope in scopes(db)}}


def mutate(db,action,v,E):
    if action=='income.set':
        if set(v)!={'owner','month','amount'}:raise E('INVALID_ACTION_VALUES')
        horizon(db,v['month'],E)
        if v['owner'] not in owners(db):raise E('INVALID_OWNER')
        amount=money(v['amount'],E);old={'owner':v['owner'],'month':v['month'],'amount':read_income(db,v['owner'],v['month'])}
        new={**old,'amount':amount}
        if old['amount'] is not None and Decimal(old['amount'])==Decimal(amount):raise E('NO_CHANGE')
        put_income(db,v['owner'],v['month'],amount)
        return old,new
    if action=='income.set_period':
        if set(v)!={'owner','valid_from','valid_to','amount'}:raise E('INVALID_ACTION_VALUES')
        horizon(db,v['valid_from'],E);horizon(db,v['valid_to'],E,end=True)
        if v['valid_to']<=v['valid_from']:raise E('INVALID_INTERVAL')
        if v['owner'] not in owners(db):raise E('INVALID_OWNER')
        amount=money(v['amount'],E)
        m=v['valid_from'];months=[]
        while m<v['valid_to']:
            months.append(m);d=date.fromisoformat(m);m=date(d.year+int(d.month==12),d.month%12+1,1).isoformat()
        old={'owner':v['owner'],'valid_from':v['valid_from'],'valid_to':v['valid_to'],'months':{m:read_income(db,v['owner'],m) for m in months}}
        new={**old,'months':{m:amount for m in months}}
        if all(a is not None and Decimal(a)==Decimal(amount) for a in old['months'].values()):raise E('NO_CHANGE')
        for m in months:put_income(db,v['owner'],m,amount)
        return old,new
    if action in ['bar.set_ist','bar.clear_ist']:
        required={'scope','month','amount'} if action=='bar.set_ist' else {'scope','month'}
        if set(v)!=required:raise E('INVALID_ACTION_VALUES')
        horizon(db,v['month'],E)
        if v['scope'] not in scopes(db):raise E('INVALID_BAR_SCOPE: no confirmed opening balance')
        amount=money(v['amount'],E,True) if action=='bar.set_ist' else None
        old={'scope':v['scope'],'month':v['month'],'amount':read_ist(db,v['scope'],v['month'])};new={**old,'amount':amount}
        if (old['amount'] is None and amount is None) or (old['amount'] is not None and amount is not None and Decimal(old['amount'])==Decimal(amount)):raise E('NO_CHANGE')
        if amount is None:db.execute('DELETE FROM observations WHERE scope=? AND month=?',(v['scope'],v['month']))
        else:put_ist(db,v['scope'],v['month'],amount)
        return old,new
    if action=='month.record':
        if set(v)-{'month','income','ist'} or 'month' not in v or not (set(v)&{'income','ist'}):raise E('INVALID_ACTION_VALUES')
        horizon(db,v['month'],E)
        if any(not isinstance(v[k],dict) or not v[k] for k in ['income','ist'] if k in v):raise E('INVALID_MONTH_VALUES')
        if set(v.get('income',{}))-set(owners(db)):raise E('INVALID_OWNER')
        if set(v.get('ist',{}))-set(scopes(db)):raise E('INVALID_BAR_SCOPE: no confirmed opening balance')
        # Validate all values before writing any record; the outer transaction also rolls back failures.
        incoming={owner:money(a,E) for owner,a in v.get('income',{}).items()}
        observed={scope:money(a,E,True) for scope,a in v.get('ist',{}).items()}
        old={'month':v['month'],'income':{owner:read_income(db,owner,v['month']) for owner in incoming},'ist':{scope:read_ist(db,scope,v['month']) for scope in observed}}
        new={'month':v['month'],'income':incoming,'ist':observed}
        if all(old[k][who] is not None and Decimal(old[k][who])==Decimal(a) for k in ['income','ist'] for who,a in new[k].items()):raise E('NO_CHANGE')
        for owner,a in incoming.items():put_income(db,owner,v['month'],a)
        for scope,a in observed.items():put_ist(db,scope,v['month'],a)
        return old,new
    raise E('UNKNOWN_ACTION')
