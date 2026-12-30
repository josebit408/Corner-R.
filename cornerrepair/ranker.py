"""Online ordering for confirmed tests. No matrix, deck or simulator access."""
from math import exp, isfinite
import random

def require(ok, reason):
    if not ok: raise ValueError(reason)

def dot(a,b):
    return sum(x*y for x,y in zip(a,b))

def sigmoid(t):
    return 1/(1+exp(-max(-40.,min(40.,t))))

def inverse(A):
    """Small positive definite system. Gauss-Jordan with partial pivoting."""
    n=len(A)
    rows=[row[:]+[float(i==j) for j in range(n)] for i,row in enumerate(A)]
    for j in range(n):
        k=max(range(j,n),key=lambda i:abs(rows[i][j]))
        rows[j],rows[k]=rows[k],rows[j]
        d=rows[j][j]
        require(abs(d)>1.e-12,'Singular curvature')
        rows[j]=[t/d for t in rows[j]]
        for i in range(n):
            if i!=j:
                rows[i]=[v-rows[i][j]*u for v,u in zip(rows[i],rows[j])]
    return [r[n:] for r in rows]

class Logistic:
    """Ridge logistic model on intercept and four normalized physical widths."""
    def __init__(self,training):
        # One pass and one failure at the center regularize the intercept.
        center=(1.,0.,0.,0.,0.)
        obs=[(center,0),(center,1)]+list(training)
        w=[0.]*5
        for _ in range(20):
            grad=[0.]+w[1:]
            H=[[float(i==j and j>0) for j in range(5)] for i in range(5)]
            for x,y in obs:
                p=sigmoid(dot(w,x))
                for i,a in enumerate(x):
                    grad[i]+=(p-y)*a
                    z=a*p*(1-p)
                    for j,b in enumerate(x): H[i][j]+=z*b
            self.V=inverse(H)
            step=[dot(row,grad) for row in self.V]
            w=[a-b for a,b in zip(w,step)]
            if max(map(abs,step))<1e-10:break
        else: raise ValueError('Initial logistic fit did not converge')
        self.w=w

    def predict(self,x):
        return sigmoid(dot(self.w,x))

    def update(self,x,y):
        # One approximate Newton update per revealed example. V is inverse curvature.
        p=self.predict(x)
        v=[dot(row,x) for row in self.V]
        h=p*(1-p)
        d=1+h*dot(x,v)
        self.w=[w+(y-p)*u/d for w,u in zip(self.w,v)]
        self.V=[[a-h*u*z/d for a,z in zip(row,v)] for row,u in zip(self.V,v)]

class Ranker:
    """begin(id,widths) -> ordered tests. finish(id,observations) accepts
    only a complete pass or first confirmed failure prefix. Use one per topology.
    costs maps test names to positive expected work in consistent units.
    Each development example is (widths, {test: 'PASS' or 'FAIL', ...}).
    """
    def __init__(self,bounds,costs,priority,training,learn=True,epsilon=0.,seed=0):
        self.bounds=tuple((k,*v) for k,v in bounds.items())
        require(len(self.bounds)==4 and all(isfinite(a) and isfinite(b) and b>a for _,a,b in self.bounds),'width bounds')
        self.costs=dict(costs)
        self.order=tuple(priority)
        require(len(self.order)==len(costs)>0 and set(self.order)==set(costs),'test names')
        require(all(isfinite(v) and v>0 for v in costs.values()),'expected costs must be positive')
        require(0<=epsilon<=1,'epsilon')
        self.rng=random.Random(seed)
        self.learn=learn
        self.eps=epsilon
        self.seen=set()
        self.pending=None
        train=[(self.x(widths),labels) for widths,labels in training]
        for _,labels in train:
            require(set(labels)==set(costs) and set(labels.values())<={'PASS','FAIL'},'incomplete training labels')
        self.models={c:Logistic((x,int(labels[c]=='FAIL')) for x,labels in train) for c in self.order}

    def x(self,widths):
        result=[1.]
        for k,a,b in self.bounds:
            w=widths[k]
            require(isfinite(w) and a<=w<=b,'out of domain: '+k)
            result.append(2*(w-a)/(b-a)-1)
        return tuple(result)

    def begin(self,identifier,widths):
        require(self.pending is None and identifier not in self.seen,'pending or duplicate design')
        x=self.x(widths)
        p={c:m.predict(x) for c,m in self.models.items()}
        scores={c:p[c]/self.costs[c] for c in p}
        order=sorted(self.order,key=lambda c:-scores[c])
        explore=self.eps>0 and self.rng.random()<self.eps
        if explore:
            order=list(self.order)
            self.rng.shuffle(order)
        self.pending=identifier,x,tuple(order)
        return dict(order=order,probability=p,score=scores,explore=explore)

    def finish(self,identifier,observations):
        require(self.pending is not None and self.pending[0]==identifier,'mismatched feedback')
        _,x,order=self.pending
        obs=list(observations)
        require(0<len(obs)<=len(order) and tuple(k for k,_ in obs)==order[:len(obs)]
                and all(v=='PASS' for _,v in obs[:-1]) and
                (obs[-1][1]=='FAIL' or (len(obs)==len(order) and obs[-1][1]=='PASS')),
                'require confirmed first FAIL prefix or complete PASS')
        if self.learn:
            for c,label in obs:self.models[c].update(x,int(label=='FAIL'))
        self.seen.add(identifier)
        self.pending=None

    def abort(self):
        """Abort on missing, invalid or numerically unresolved measurements."""
        self.pending=None
