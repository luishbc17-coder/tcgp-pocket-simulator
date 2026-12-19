"""Approximate uncertainty for technical simulations, not real-world win odds.
Common seeds pair experimental conditions, not identical game trajectories.
"""
from math import sqrt
from statistics import NormalDist


def wilson(wins, games, z=1.96):
    if not games: return (0., 1.)
    p=wins/games; d=1+z*z/games
    center=(p+z*z/(2*games))/d
    half=z*sqrt(p*(1-p)/games+z*z/(4*games*games))/d
    return max(0.,center-half),min(1.,center+half)


def paired_interval(up, down, n, comparisons=1):
    """Simultaneous Wilson bounds for the two discordant proportions."""
    z=NormalDist().inv_cdf(1-.05/(4*max(1,comparisons)))
    l1,h1=wilson(up,n,z); l2,h2=wilson(down,n,z)
    return max(-1.,l1-h2),min(1.,h1-l2)


def compare(candidate, reference, *, rival=None, comparisons=1):
    """Conservative approximate simultaneous interval on a win-rate difference.
    Paired by exact seed and rival; use Wilson intervals of discordant proportions
    (Bonferroni) rather than a zero-variance normal interval at all ties.
    Draws count as non-wins. Fallback: marginal Wilson difference, no pairing claim.
    """
    a=[r for r in candidate['rivals'] if rival is None or r['name']==rival]
    b=[r for r in reference['rivals'] if rival is None or r['name']==rival]
    if not a or len(a)!=len(b) or any(x['name']!=y['name'] or x['played']!=y['played'] for x,y in zip(a,b)):
        raise ValueError('Confrontos não comparáveis.')
    n=sum(x['played'] for x in a); aw=sum(x['wins'] for x in a); bw=sum(x['wins'] for x in b)
    z=NormalDist().inv_cdf(1-.05/(4*max(1,comparisons)))
    paired=all(x.get('round_outcomes') is not None and y.get('round_outcomes') is not None
               and x.get('round_seed') is not None and x['round_seed']==y.get('round_seed')
               and len(x['round_outcomes'])==len(y['round_outcomes'])==x['played']
               and all(v in ('left','right','draw') for v in x['round_outcomes']+y['round_outcomes'])
               and x['round_outcomes'].count('left')==x['wins'] and y['round_outcomes'].count('left')==y['wins']
               for x,y in zip(a,b))
    if paired:
        up=down=0
        for x,y in zip(a,b):
            for i,j in zip(x['round_outcomes'],y['round_outcomes']):
                up+=i=='left' and j!='left'; down+=j=='left' and i!='left'
        lo,hi=paired_interval(up,down,n,comparisons)
    else:
        up=down=None
        l1,h1=wilson(aw,n,z); l2,h2=wilson(bw,n,z)
        lo,hi=l1-h2,h1-l2
    return dict(delta=(aw-bw)/n,lower=max(-1.,lo),upper=min(1.,hi),games=n,paired=paired,
                improved_pairs=up,worsened_pairs=down,comparisons=comparisons,
                method='paired_discordance_wilson_bonferroni' if paired else 'marginal_wilson_bonferroni')


def conservative_merit(screen, metrics, objective, merit):
    # Use lower Wilson estimates of win/priority/worst/order, retaining focus
    # measures as observed objectives (not pretending attacks are independent).
    m=dict(metrics); n=screen['games']; rows=screen['rivals']
    m['win']=wilson(screen['wins'],n)[0]
    m['worst']=min(wilson(r['wins'],r['played'])[0] for r in rows)
    # priority rate already computed on one rival or on the overall sample.
    m['priority']=wilson(metrics['priority']*rows[0]['played'],rows[0]['played'])[0]
    m['first']=wilson(sum(r['first_wins'] for r in rows),n//2)[0]
    m['second']=wilson(sum(r['second_wins'] for r in rows),n//2)[0]
    return merit(m,objective)
