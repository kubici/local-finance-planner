"""Explicit display-only identities; never create source openings/observations."""
from copy import deepcopy
from fractions import Fraction as F
from runtime import core

FIELDS=('bar','soll','ist')

def difference(a,b):
    return None if a is None or b is None else core.display(F(str(a))-F(str(b)))

def derived_values(a,b):
    result={k:difference(a.get(k),b.get(k)) for k in FIELDS}
    result['deviation']=difference(result['ist'],result['soll'])
    observed=(a.get('ist') is not None,b.get('ist') is not None)
    result['balance_origin']='derived_ist' if all(observed) else 'derived_mixed' if any(observed) else 'derived_soll'
    return result

def apply(plan,definitions):
    """Return an independent view. A missing definition leaves the plan unchanged."""
    if not isinstance(definitions,dict):raise ValueError('INVALID_BALANCE_DERIVATIONS')
    out=deepcopy(plan)
    for target,rule in definitions.items():
        if not isinstance(rule,dict) or set(rule)!={'minuend','subtrahend'}:raise ValueError('INVALID_BALANCE_DERIVATION')
        a,b=rule['minuend'],rule['subtrahend']
        if len({target,a,b})!=3 or a in definitions or b in definitions:raise ValueError('CYCLIC_BALANCE_DERIVATION')
        if any(s not in plan['scopes'] for s in [target,a,b]):raise ValueError('UNKNOWN_BALANCE_SCOPE')
        own=out['scopes'][target]
        if own.get('balance_known',True) or any(r.get('ist') is not None or r.get('bar') is not None for r in own['rows']):raise ValueError('DIRECT_BALANCE_PROTECTED')
        ar=plan['scopes'][a]['rows'];br=plan['scopes'][b]['rows']
        months=[r['month'] for r in own['rows']]
        if len(set(months))!=len(months) or months!=[r['month'] for r in ar] or months!=[r['month'] for r in br]:raise ValueError('BALANCE_MONTH_MISMATCH')
        for r,x,y in zip(own['rows'],ar,br):
            if any(v.get(key) is None for v in (x,y) for key in ('bar','soll')):raise ValueError('MISSING_SOURCE_BALANCE')
            r.update(derived_values(x,y))
            for historic in ['reference','previous']:
                if x.get(historic) is None or y.get(historic) is None:
                    r[historic]=None;continue
                h,k=x[historic],y[historic]
                if r.get(historic) is not None:raise ValueError('DIRECT_REFERENCE_PROTECTED')
                r[historic]={key:difference(h.get(key),k.get(key)) for key in set(h)|set(k) if key not in {'balance_origin','deviation'}}
                r[historic].update(derived_values(h,k))
        own.update(balance_known=True,balance_derivation=deepcopy(rule))
    return out
