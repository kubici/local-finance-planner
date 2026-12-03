"""Funding view of existing monthly costs; never a second Balance deduction."""
from fractions import Fraction as F
from core import balanced_display


def project(trace, roles, targets, variable_target=None):
    totals={a:{'person_a':F(0),'person_b':F(0)} for a in targets}
    for entry in trace:
        account=entry['account_id']
        if entry['kind']=='variable':
            if roles.get(entry['position_id']) != 'budget':
                account=variable_target
        elif account==variable_target and variable_target is not None:
            continue  # Joint contribution is the explicitly planned variable budget.
        elif roles.get(entry['position_id'])!='recurring' or entry['kind'] not in {'expense','savings','income'}:
            continue
        if account not in totals:
            continue
        sign=-1 if entry['kind']=='income' else 1
        for person in ['person_a','person_b']:
            exact=entry['shares'][person]['exact'] if entry['shares'][person] is not None else None
            if exact is None:totals[account][person]=None
            elif totals[account][person] is not None:totals[account][person]+=sign*F(exact)
    out={}
    for account,shares in totals.items():
        k,s=shares['person_a'],shares['person_b']
        out[account]={'exact':{p:None if v is None else str(v) for p,v in shares.items()},'display':balanced_display(k,s)}
    return out
