import json, numpy as np, trimesh, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.collections import PolyCollection
plt.rcParams["font.family"]="DejaVu Sans"
C=json.load(open("clasificacion.json")); idx={o["i"]:o for o in json.load(open("step_parts/index.json"))}
mallas=[]
for r in C["res"]:
    if idx[r["i"]]["cg"][0] < -100: continue
    m=trimesh.load(f"step_parts/{r['i']:03d}.stl"); mallas.append((m, r))
iman=trimesh.creation.cylinder(radius=12.5,height=20,sections=40); iman.apply_translation([368,-19.5,138])
V=np.vstack([m.vertices for m,_ in mallas]+[iman.vertices]); z0=V[:,2].min()
fig,ax=plt.subplots(1,2,figsize=(15,7.6),dpi=160,gridspec_kw={"width_ratios":[1,1.05]})
def proyectar(a,i,j,col_fn):
    for m,r in mallas+[(iman,{"material":"iman","grupo":"brazo2"})]:
        t=m.vertices[m.faces][:,:,[i,j]].copy()
        if j==2: t[:,:,1]-=z0
        ax[a].add_collection(PolyCollection(t,facecolors=col_fn(r),edgecolors="none"))
col=lambda r: "#3a3a3a" if r["material"]=="motor" else "#7d8288" if r["material"] in ("acero","iman") else "#E8A23A" if r["grupo"] in ("columna","carro","brazo2") else "#B8BDC4"
proyectar(0,0,2,col); proyectar(1,0,1,col)
E1,E2,E3=np.array([42.5,0]),np.array([261,65.6]),np.array([368,-19.5])
def cota(a,p1,p2,txt,off,c="#1A1A1A",lado=1):
    p1,p2=np.array(p1,float),np.array(p2,float); d=p2-p1; n=np.array([-d[1],d[0]])/np.linalg.norm(d)*off
    q1,q2=p1+n,p2+n
    ax[a].plot(*zip(p1,q1+n*0.15),color=c,lw=0.7); ax[a].plot(*zip(p2,q2+n*0.15),color=c,lw=0.7)
    ax[a].annotate("",xy=q2,xytext=q1,arrowprops=dict(arrowstyle="<->",color=c,lw=1.1))
    m=(q1+q2)/2+n/np.linalg.norm(n)*9*lado
    ax[a].text(*m,txt,ha="center",va="center",fontsize=9.5,color=c,weight="bold",rotation=np.degrees(np.arctan2(d[1],d[0])) if abs(d[0])>abs(d[1]) else 90,
               bbox=dict(fc="white",ec="none",pad=0.4))
H=V[:,2].max()-z0
# Vista frontal (X-Z)
cota(0,(V[:,0].min(),0),(V[:,0].min(),H),f"{H:.0f} mm",-30,lado=-1)
zA=241-z0
cota(0,(470,zA-250),(470,zA),"carrera Z 250 mm",-12,"#2E9E5B",lado=-1)
ax[0].plot([42.5,42.5],[-15,H+20],color="#D64545",ls="-.",lw=1); ax[0].text(48,-25,"eje J1",color="#D64545",fontsize=9)
for xx,n_ in ((261,"J2"),(368,"electroimán")):
    ax[0].plot([xx,xx],[60,300],color="#D64545",ls="-.",lw=0.8)
ax[0].set_title("Vista frontal",fontsize=11,weight="bold")
# Vista superior (X-Y)
ax[1].plot(*zip(E1,E2),color="#2F6FD0",lw=1.6,ls="--"); ax[1].plot(*zip(E2,E3),color="#E08A1E",lw=1.6,ls="--")
cota(1,E1,E2,"L₁ = 228 mm",30,"#2F6FD0"); cota(1,E2,E3,"L₂ = 136.5 mm",28,"#E08A1E")
bx0,bx1=V[:,0].min(),idx[1]["bbox"][3]; by0,by1=idx[1]["bbox"][1],idx[1]["bbox"][4]
cota(1,(bx0,by0),(bx1,by0),f"base {bx1-bx0:.0f} mm",-22)
cota(1,(bx0,by0),(bx0,by1),f"{by1-by0:.0f} mm",22,lado=-1)
ax[1].add_patch(plt.Circle(E1,60,fill=False,color="#555",ls=":")); ax[1].text(42.5,-78,"Ø120 columna",ha="center",fontsize=8.5,color="#555")
for p,n_ in ((E1,"J1"),(E2,"J2"),(E3,"electroimán")):
    ax[1].plot(*p,"+",color="#D64545",ms=14,mew=1.6); ax[1].text(p[0]+6,p[1]+8,n_,color="#D64545",fontsize=9,weight="bold")
ax[1].set_title("Vista superior (pose del CAD, θ₂ ≈ −55°)",fontsize=11,weight="bold")
for a in ax: a.set_aspect("equal"); a.autoscale(); a.axis("off")
ax[0].set_xlim(-170,520); ax[0].set_ylim(-45,H+70); ax[1].set_xlim(-170,470); ax[1].set_ylim(-140,190)
fig.suptitle("Plano de dimensiones generales (cotas en mm, obtenidas del modelo CAD; sin la pinza original)",fontsize=12,weight="bold",color="#1A1A1A")
plt.tight_layout(); plt.savefig("fig_plano.png",facecolor="white"); print("H",H, "base", bx1-bx0, by1-by0)
