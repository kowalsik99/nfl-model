"""Does a player's season record at a line add anything to the stats model? Run: python backtest_history.py (2022 onward)"""
import numpy as np, polars as pl
from nfl_data import load
from player_model import *
rows=history_rows(load("player_games"),game_table())
out=[]
for season in range(2022,2027):
    model=PlayerModel(rows.filter(pl.col("season")<season))
    now=rows.filter((pl.col("season")==season)&pl.col("touchdowns").is_not_null())
    for stat in ("rush_yds","rec_yds","receptions"):
        f=model.eligible(now,stat); g=model.project(f,stat)
        prior={}
        for i,(pid,wk) in enumerate(f.select("gsis_id","week").rows()): prior.setdefault(pid,[]).append((wk,i))
        y=f[stat].to_numpy().astype(float); w=f["week"].to_numpy()
        for pid,l in prior.items():
            idx=[i for _,i in sorted(l)]
            for k,i in enumerate(idx):
                if k<8 or g[i]<SMALLEST[stat]: continue
                past=y[idx[:k]]
                for m in (0.6,0.8,1.0,1.25):
                    line=np.floor(g[i]*m)+.5; p=chance_over(g[i],line,model.spread[stat]); h=(past>line).mean()
                    for side in (0,1):
                        q=p if side==0 else 1-p; hh=h if side==0 else 1-h
                        if .55<=q<=.75: out.append((stat,side,q,hh,(y[i]>line)==(side==0)))
o=np.array([(q,h,r) for _,_,q,h,r in out],float)
print("n",len(o),"all: said",o[:,0].mean().round(3),"hit",o[:,2].mean().round(3))
for lo,hi in ((0,.45),(.45,.55),(.55,.65),(.65,.8),(.8,1.01)):
    p=o[(o[:,1]>=lo)&(o[:,1]<hi)]; print(f"season history {lo:.0%}-{min(hi,1):.0%}: said {p[:,0].mean():.3f} hit {p[:,2].mean():.3f} n={len(p)}")
