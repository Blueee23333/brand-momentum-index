import pandas as pd, numpy as np, matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
plt.rcParams.update({'font.family':'Liberation Sans','font.size':15,'axes.edgecolor':'#9A9A9A','axes.linewidth':0.8,
 'axes.spines.top':False,'axes.spines.right':False,'xtick.color':'#555','ytick.color':'#222','axes.labelcolor':'#444',
 'savefig.dpi':200,'figure.facecolor':'none','axes.facecolor':'none'})
INK,GREY,LIGHT,TEAL,GREEN,RED='#1A1A1A','#B5B5B5','#E4E4E4','#1E9BAE','#2E7D4F','#B23A3A'
R='outputs/v3_index/'
cur=pd.read_csv(R+'momentum_index_current.csv'); wk=pd.read_csv(R+'momentum_index_weekly.csv',parse_dates=['week'])
def nice(b):
    keep={'BANG & OLUFSEN':'Bang & Olufsen','USM':'USM','PBM':'PBM','HOUSE OF CAPRICORN':'House of Capricorn','BORGO DELLE TOVAGLIE':'Borgo delle Tovaglie','NUVOLE DI STOFFA':'Nuvole di Stoffa','LANGE PRODUCTION':'Lange Production','CATELLANI & SMITH':'Catellani & Smith'}
    return keep.get(b,b.title())
def save(fig,name): fig.savefig('outputs/v3_index/slide_charts/'+name,bbox_inches='tight',transparent=True); plt.close(fig)

# A PCA weights
gt=[('4-week momentum',.31),('8-week momentum',.49),('12-week momentum',.56),('Level vs own year',.59)]
ig=[('4-week engagement',.39),('8-week engagement',.49),('8-week posting',.46),('Engagement level',.63)]
fig,axs=plt.subplots(1,2,figsize=(11,3.6),sharex=True)
for ax,data,title,col in [(axs[0],gt,'GOOGLE TRENDS SCORE',INK),(axs[1],ig,'INSTAGRAM SCORE',TEAL)]:
    labs=[d[0] for d in data][::-1]; vals=[d[1] for d in data][::-1]
    ax.barh(labs,vals,color=col,height=.55)
    for i,v in enumerate(vals): ax.text(v+.015,i,f'{v:.2f}',va='center',fontsize=14,color=INK)
    ax.set_title(title,loc='left',fontsize=14,fontweight='bold',color=INK,pad=10)
    ax.set_xlim(0,.75); ax.xaxis.set_visible(False); ax.spines['bottom'].set_visible(False); ax.tick_params(left=False)
fig.tight_layout(w_pad=4); save(fig,'pca_weights.png')

# B dumbbell flagged brands
flag=cur[cur.signal!='Stable / mixed'].copy()
extra=cur[cur.brand_name.isin(['JELLYCAT'])]
d=pd.concat([flag,extra]).sort_values('momentum_index_now')
fig,ax=plt.subplots(figsize=(9.5,6.2))
ax.axvspan(45,55,color=LIGHT,zorder=0); ax.axvline(50,color='#8A8A8A',ls=(0,(3,3)),lw=1)
for i,(_,r) in enumerate(d.iterrows()):
    c=GREEN if r.signal.startswith('Green') else RED if r.signal.startswith('Red') else '#8A8A8A'
    ax.plot([r.momentum_index_4w_ago,r.momentum_index_now],[i,i],color=c,lw=2.5,zorder=2)
    ax.scatter(r.momentum_index_4w_ago,i,s=55,facecolor='white',edgecolor=c,lw=1.8,zorder=3)
    ax.scatter(r.momentum_index_now,i,s=85,color=c,zorder=4)
    ax.text(101,i,f'{r.momentum_index_now:.0f}',va='center',fontsize=14,color=c,fontweight='bold')
ax.set_yticks(range(len(d))); ax.set_yticklabels([nice(b) for b in d.brand_name],fontsize=15)
ax.set_xlim(0,100); ax.set_xticks([0,25,50,75,100]); ax.tick_params(left=False)
ax.spines['left'].set_visible(False)
ax.text(50,len(d)-.2,'typical week',ha='center',fontsize=12,color='#666')
ax.set_xlabel('Momentum index   (○ four weeks ago   ● week of 22 Nov 2026)',fontsize=13)
save(fig,'index_now.png')

# C quadrant
q=cur[cur.has_ig].copy()
fig,ax=plt.subplots(figsize=(9,6.6))
ax.axhline(50,color='#8A8A8A',lw=1); ax.axvline(50,color='#8A8A8A',lw=1)
ax.set_xlim(15,82); ax.set_ylim(36,80)
lab={'CASE':(1.3,0,'left'),'NADE':(1.3,0,'left'),'SPEXTRUM':(-1.3,0,'right'),'HAVILAND':(1.3,0,'left'),
'JELLYCAT':(1.3,-.4,'left'),'NUVOLE DI STOFFA':(0,1.6,'center'),'BANG & OLUFSEN':(0,-2.4,'center'),
'HOUSE OF CAPRICORN':(-1.2,1.2,'right'),'MEPRA':(1.2,1.2,'left'),'CORSI DESIGN':(1.3,0,'left'),'KRUG':(1.3,0,'left'),'LES PAS PETITS':(0,1.6,'center')}
for _,r in q.iterrows():
    hot=r.signal.startswith('Green'); cold=r.signal.startswith('Red')
    c=GREEN if hot else RED if cold else '#7A7A7A'
    ax.scatter(r.search_score,r.instagram_score,s=120 if (hot or cold) else 70,color=c,zorder=3,edgecolor='white',lw=1)
    if r.brand_name in lab:
        dx,dy,ha=lab[r.brand_name]
        ax.text(r.search_score+dx,r.instagram_score+dy,nice(r.brand_name),fontsize=13,color=c if c!='#7A7A7A' else INK,ha=ha,va='center',fontweight='bold' if (hot or cold) else 'normal')
kw=dict(fontsize=13,color='#666',fontweight='bold')
ax.text(80,78.5,'HOT ON BOTH',ha='right',va='top',**kw); ax.text(16.5,78.5,'INSTAGRAM-LED',va='top',**kw)
ax.text(80,37,'GOOGLE TRENDS-LED',ha='right',**kw); ax.text(16.5,37,'COOL ON BOTH',**kw)
ax.set_xlabel('Google Trends score (50 = typical week)'); ax.set_ylabel('Instagram score (50 = typical week)')
save(fig,'quadrant.png')

# D trajectories
sel={'NADE':GREEN,'CASE':GREEN,'VAISSELLE':GREEN,'BANG & OLUFSEN':RED,'HOUSE OF CAPRICORN':RED}
wk=wk.sort_values('week'); wk['sm']=wk.groupby('brand_name').momentum_index.transform(lambda s: s.rolling(3,min_periods=1).mean())
w=wk[wk.week>=wk.week.max()-pd.Timedelta(weeks=19)]
fig,ax=plt.subplots(figsize=(10,5.6))
ax.axhspan(45,55,color=LIGHT,zorder=0); ax.text(w.week.min(),55.8,'typical week (45–55)',fontsize=11,color='#777')
ends=[]
for b,c in sel.items():
    g=w[w.brand_name==b]; ax.plot(g.week,g.sm,color=c,lw=2.8,zorder=3)
    ends.append((g.sm.iloc[-1],b,c))
ends.sort(); placed=[]
for v,b,c in ends:
    y=v
    for p in placed:
        if abs(y-p)<4.2: y=p+4.2
    placed.append(y)
    ax.text(w.week.max()+pd.Timedelta(days=4),y,nice(b),color=c,fontsize=13,va='center',fontweight='bold')
ax.set_ylim(15,85); ax.set_ylabel('Momentum index (3-week average)')
import matplotlib.dates as mdates
ax.xaxis.set_major_formatter(mdates.DateFormatter('%b')); ax.xaxis.set_major_locator(mdates.MonthLocator())
save(fig,'trajectories.png')

# E model bars
models=['Chronos-2','SARIMAX','LSTM','Prophet','PCA index','Baseline:\nmomentum','Baseline:\nlast year']
a=[.334,.267,.231,.016,-.020,-.050,-.073]; b=[.443,.360,.303,.145,-.144,-.094,.092]
x=np.arange(len(models)); fig,ax=plt.subplots(figsize=(11,5.2))
ax.bar(x-.19,a,.36,color=[TEAL]+[INK]*6,label='80/20 test (Apr–Nov 2026)')
ax.bar(x+.19,b,.36,color=['#8FD0DA']+[GREY]*6,label='52-week check (Nov 2025–Nov 2026)')
for xi,v in zip(x-.19,a): ax.text(xi,v+(.012 if v>=0 else -.035),f'{v:.2f}',ha='center',fontsize=12)
for xi,v in zip(x+.19,b): ax.text(xi,v+(.012 if v>=0 else -.035),f'{v:.2f}',ha='center',fontsize=12,color='#555')
ax.axhline(0,color='#555',lw=1); ax.set_xticks(x); ax.set_xticklabels(models,fontsize=13); ax.tick_params(bottom=False)
ax.set_ylabel('Ranking accuracy (Spearman)'); ax.set_ylim(-.2,.52)
ax.legend(frameon=False,fontsize=12,loc='upper right')
save(fig,'model_bars.png')

# F backtest
lab=['Chronos-2\nexpected to rise','Chronos-2\nexpected to fall','Baseline\nexpected to rise','Baseline\nexpected to fall']
v=[2.0,-24.9,-14.8,1.8]; cols=[TEAL,TEAL,GREY,GREY]
fig,ax=plt.subplots(figsize=(9,5.2)); y=np.arange(4)[::-1]
ax.barh(y,v,color=cols,height=.55); ax.axvline(0,color='#555',lw=1)
ax.axvline(-5.6,color='#777',ls=(0,(4,3)),lw=1.2); ax.text(-5.6,3.55,'All 30 brands  −5.6%',ha='center',fontsize=12,color='#555')
for yi,val in zip(y,v): ax.text(val+(.8 if val>=0 else -.8),yi,f'{val:+.1f}%'.replace('-','−'),va='center',ha='left' if val>=0 else 'right',fontsize=14,fontweight='bold')
ax.set_yticks(y); ax.set_yticklabels(lab,fontsize=13); ax.set_xlim(-32,8); ax.tick_params(left=False); ax.spines['left'].set_visible(False)
ax.set_xlabel('Actual change in Google Trends over the next 8 weeks')
ax.xaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(lambda t,_: f'{t:.0f}%'.replace('-','−')))
save(fig,'backtest.png')
print('ok')
