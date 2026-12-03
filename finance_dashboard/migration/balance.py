"""Pure monthly legacy Balance projection. Exact arithmetic; no storage or LLM.
This is budget-driven continuity, not a dated bank-payment forecast.
"""
from fractions import Fraction


def project(opening_balance, monthly_flows, observations):
    current=Fraction(str(opening_balance))
    output=[]
    previous=None
    for month,flow in monthly_flows:
        if previous is not None and month<=previous:
            raise ValueError('Months must be unique and ordered')
        previous=month
        opening=current
        soll=opening+Fraction(str(flow))
        ist=observations.get(month)
        observed=ist is not None
        ist=None if not observed else Fraction(str(ist))
        current=ist if observed else soll
        output.append({'month':month,'opening':opening,'net_monthly_budget':Fraction(str(flow)),
                       'soll':soll,'ist':ist,'bar':current,
                       'deviation':None if not observed else ist-soll,
                       'balance_origin':'observed_ist' if observed else 'budget_projection',
                       'next_opening':current})
    return output


def serialize(rows):
    def amount(v):
        if v is None:return None
        sign=-1 if v<0 else 1;x=abs(v)*100
        cents=sign*((2*x.numerator+x.denominator)//(2*x.denominator))
        return {'exact':f'{v.numerator}/{v.denominator}',
                'display_eur':f'{"-" if cents<0 else ""}{abs(cents)//100}.{abs(cents)%100:02}'}
    return [{k:amount(v) if isinstance(v,Fraction) else v for k,v in row.items()} for row in rows]
