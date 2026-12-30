"""Deterministic radius choices. No archive, case name or cache state enters the ranking."""
import itertools
import math

from . import study as st, decks
from .common import LIMITS, need

METHODS = ('cap2', 'cap3', 'cap4', 'hard_gate', 'adaptive')
LIMIT = 950
BOUNDS = ((13,20),(6,10))
need(st.CFG['max_calls_per_arm']==LIMIT and st.CFG['bounds']['single']==[list(k) for k in BOUNDS],
     'Search limits changed')

def radius(x,y):
    return max(abs(a-b) for a,b in zip(x,y))

def guard_vector(poll):
    """Normalized margin order is DC, then gain, UGF and PM if sampled."""
    limits=LIMITS['ac_agreement']
    ac=(limits['gain_db']/2,limits['ugf_relative']*10/0.5,limits['pm_deg']/5)
    guard=[]
    for q,stop in poll['panel']:
        need(stop in ('DC','AC0','AC1'),'Unrecognized constraint panel')
        guard += [0.0]*16
        if stop!='DC':
            guard.extend(ac)
    need(len(guard)==len(poll['base']),'Unexpected margin vector')
    return guard

def proposals(poll):
    """One candidate per joint distance from the first measured local panel."""
    x=tuple(poll['code'])
    base=poll['base']
    guard=guard_vector(poll)
    active=[i for i,b in enumerate(base) if b<0]
    need(active and all(math.isfinite(q) for q in base),'No signed violation')
    slope={}
    for row in poll['axis']:
        if row['z'] is None:
            continue
        d=tuple(i-j for i,j in zip(row['code'],x))
        need(sum(map(abs,d))==1 and len(row['z'])==len(base),'Not a unit probe')
        slope[d]=tuple(a-b for a,b in zip(row['z'],base))
    groups={r:[] for r in range(1,5)}
    for y in itertools.product(*(range(lo,hi+1) for lo,hi in BOUNDS)):
        r=radius(x,y)
        if r not in groups:
            continue
        delta=tuple(a-b for a,b in zip(y,x))
        terms=[(abs(d),tuple((1 if d>0 else -1) if j==i else 0 for j in range(2)))
               for i,d in enumerate(delta) if d]
        if not all(t in slope for _,t in terms):
            continue
        pred=[b+math.fsum(n*slope[t][i] for n,t in terms) for i,b in enumerate(base)]
        if not all(math.isfinite(a) and (b<0 or a>=0) for a,b in zip(pred,base)):
            continue
        hard=min(pred[i] for i in active)
        if hard<=min(base):
            continue
        groups[r].append(dict(code=list(y),radius=r,l1=sum(map(abs,delta)),hard_slack=hard,
            guard_slack=min(pred[i]-guard[i] for i in active),predicted_active=[pred[i] for i in active]))
    def rank(p):
        s=round(p['guard_slack'],12)
        return (0,p['l1'],-s,p['code']) if p['guard_slack']>=0 else (1,-s,p['l1'],p['code'])
    best={k:min(g,key=rank) for k,g in groups.items() if g}
    gates={field:next((k for k,g in groups.items() if any(p[field]>=0 for p in g)),None)
           for field in ('hard_slack','guard_slack')}
    return dict(shells=best,hard=gates['hard_slack'],guarded=gates['guard_slack'],
                active=active,original=[base[i] for i in active],
                buffers=[guard[i] for i in active],eligible=sum(map(len,groups.values())))

def priority(method,models):
    need(method in METHODS,'Unknown method')
    if method in ('cap2','cap3','cap4') or not models:
        return None
    gate=models['guarded' if method=='adaptive' else 'hard']
    return gate if gate in (3,4) else None

def decide(case,method,fetch):
    """Private per-policy measurement ledger. The caller may deduplicate physical jobs."""
    need(method in METHODS and case[1]=='single','Arm specification')
    a=st.Arm(case,'maximin',fetch)
    root=case[2]
    attempted=set()
    proposals_at_start=None
    shortcut=None
    attempts=[]
    initial=final='UNVERIFIED'
    reason='search exhausted'
    endpoint=None
    def check(code,phase):
        nonlocal initial,final,reason,endpoint
        code=tuple(code)
        need(st.legal('single',code) and code not in attempted and radius(code,root)<=4,'Illegal trial')
        attempted.add(code)
        a.phase=phase
        before=len(a.used)
        result=a.check(code)
        if phase=='grid0':
            initial=result['status']
        final=result['status']
        endpoint=code
        trial=dict(phase=phase,code=list(code),radius=radius(root,code),calls=len(a.used)-before,
                   total=len(a.used),status=final,passed_points=result['all_pass'])
        if 'witness' in result:
            trial.update(point=decks.slug(tuple(result['witness'])),block=result['block'])
        attempts.append(trial)
        if final=='PASS':
            required={st.identity(case,code,q,k,i,p) for q in decks.FULL for k,i,p in decks.SUITES}
            need(len(required)==450 and required<=set(a.used) and result['all_pass']==45,'Incomplete acceptance')
            reason='45-point pass'
        elif final=='UNVERIFIED':
            reason='profile disagreement'
        elif result.get('block')=='STEP':
            reason='transient violation outside static repair'
        return result
    def stopped(res):
        return res['status']!='FAIL' or res.get('block')=='STEP'
    def search():
        nonlocal proposals_at_start,shortcut,reason,final
        first=check(root,'grid0')
        if stopped(first):
            return
        a.phase='poll1'
        y,detail=a.select(root,first)
        if not a.polls:
            reason=detail
            if detail=='uncertain diagnostic panel':
                final='UNVERIFIED'
            return
        proposals_at_start=proposals(a.polls[0])
        outer={k:tuple(p['code']) for k,p in proposals_at_start['shells'].items() if k>=3}
        shortcut=priority(method,proposals_at_start)
        if shortcut is not None:
            res=check(outer[shortcut],'jump'+str(shortcut))
            if stopped(res):
                return
        if y is not None:
            res=check(y,'grid1')
            if stopped(res):
                return
            a.phase='poll2'
            z,detail=a.select(y,res)
            if z is not None:
                res=check(z,'grid2')
                if stopped(res):
                    return
            elif detail=='uncertain diagnostic panel':
                final='UNVERIFIED'
                reason=detail
                return
        max_radius={'cap2':2,'cap3':3}.get(method,4)
        for k in range(3,max_radius+1):
            if k in outer and outer[k] not in attempted:
                if stopped(check(outer[k],'extension'+str(k))):
                    return
    try:
        search()
    except st.Limit:
        reason=f'{LIMIT}-call limit'
        final='UNVERIFIED'
        endpoint=None
    return dict(start=case[0],method=method,origin=list(root),initial=initial,final=final,
                recovered=initial=='FAIL' and final=='PASS' and root!=endpoint,
                endpoint=list(endpoint) if endpoint is not None else None,
                reason=reason,logical_calls=len(a.used),jump=shortcut,model=proposals_at_start,
                attempts=attempts)
