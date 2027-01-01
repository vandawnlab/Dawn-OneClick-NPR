# SPDX-License-Identifier: GPL-3.0-or-later
"""Grid-built characters in three cuts. X is right, -Y faces the viewer, Z is up."""
import math
from .voxelart import Clay, BASE, tint

# Neck, skirt hem, hips, shoulder width, sleeve reach, head cross sections.
CUTS={
 'CAMPUS':(24,10,14,4,8,(3,5,6,7,7,7,7,7,7,7,6,6,5,4,2)),
 'PUFF':(12,4,6,5,7,(4,6,8,9,10,11,11,11,11,11,11,11,11,10,10,9,8,7,5,3)),
 'DETAIL':(61,27,39,9,14,(4,6,8,9,10,10,11,12,12,12,12,12,12,12,12,12,12,11,10,10,9,8,6,4))}
SIZES={'CAMPUS':48,'PUFF':48,'DETAIL':96}
STYLES={'CAMPUS':'校园像素','PUFF':'团子像素','DETAIL':'精绘像素'}

def pivots(cut):
    neck,hem,hip,sw,arm,rows=CUTS[cut]
    foot={'CAMPUS':3,'PUFF':2,'DETAIL':5}[cut]
    return dict(body=(0,0,hip),head=(0,0,neck),armL=(-sw,0,neck-3),armR=(sw,0,neck-3),
                footL=(-foot,0,hip-1),footR=(foot,0,hip-1),trail=(0,3,hip+1))

def shades(base,cut):
    p=BASE.copy();p.update(base)
    p['line']='302638'if cut!='PUFF'else'453041'
    p['edge']='262231'if cut=='CAMPUS'else'3b2935'if cut=='PUFF'else'171321'
    p['skin']='ffe0c9';p['skin2']='edac92';p['skin3']='ffc9ae'
    p['lip']='b45b60';p['cheek']='f5978b';p['white']='fff9ea'
    p['warm']='e7d8ce';p['cool']='9291ab'
    p['navy']='3a384b';p['shadow']='67546a'
    p['shadecloth']=tint(p['c0'],'2b2244',.25)
    p['silk']=tint(p['silver'],p['paper'],.52)
    p['tulle']=tint(p['c3'],'ffffff',.60)
    p['h5']=tint(p['h0'],p['edge'],.62)
    p['h6']=tint(p['h1'],p['h2'],.49)
    p['ht']=tint(p['h3'],p['h4'],.57)
    p['c4']=tint(p['c3'],'fff7ce',.65)
    p['glass']=tint(p['eye2'],'fffafa',.66)
    p['sock']='f6eeec'
    return p

class Mini(Clay):
    def __init__(self,cut):
        super().__init__()
        self.cut=cut
        self.neck,self.hem,self.hip,self.sw,self.arm,self.rows=CUTS[cut]
        self.h=max(self.rows)
        self.du=2 if cut=='DETAIL' else 1
        self.little=cut=='PUFF'
        self.detail=cut=='DETAIL'
        self.limits=(0,0)
    def skin(self):
        # Front and back of the actual solid, not an image billboard.
        a,b={},{}
        for x,y,z in self.p:
            k=x,z
            if k not in a:a[k]=y;b[k]=y
            else:a[k]=min(a[k],y);b[k]=max(b[k],y)
        self.f=a;self.b=b
    def draw(self,x,z,c,back=False,thick=1):
        x,z=int(round(x)),int(round(z))
        y=(self.b if back else self.f).get((x,z))
        if y is None:return
        for t in range(thick):
            a=(x,y+(-1 if back else 1)*t,z)
            if a in self.p:self.p[a]=c
    def line(self,coords,c,back=False,thick=1):
        for a,b in zip(coords,coords[1:]):
            n=max(1,int(max(abs(a[0]-b[0]),abs(a[1]-b[1]))))
            for j in range(n+1):
                self.draw(round(a[0]+(b[0]-a[0])*j/n),round(a[1]+(b[1]-a[1])*j/n),c,back,thick)
    def stamp2(self,x,z,art,map_,s=1,back=False):
        for dy,row in enumerate(art):
            for dx,ch in enumerate(row):
                if ch in map_:self.draw(x+s*dx,z-dy,map_[ch],back)

def head(m,hair,hat,expression):
    m.choose('head')
    w=m.h;H=len(m.rows);n=m.neck
    d=m.detail;q=m.little;b=m.du
    eyes=5 if d else 4
    face=w-(4 if q else 3)
    for t,radius in enumerate(m.rows):
        z=n+t
        depth=max(2.,radius*.836)
        m.oval(0,0,z,radius+.38,depth+.21,'h2',2.66)
    for (x,y,z),base in list(m.p.items()):
        t=z-n;xx=abs(x)
        h=t/H
        c='h3' if h>.48 else'h2' if h>.3 else'h1'
        if y>=0:
            if t<eyes:c='h0'if (x+2)%5==0 else'h1'
            if t>eyes and t<.58*H and (x+int(h*5))%(4 if not d else 6)==0:c='h1'
            if y>w*.52 and t>.60*H:c='h2'
        if xx>w*.73 and t<.6*H:c='h1' if (y+t//3)%6 else'h0'
        if t<3 and xx>w*.53:c='h0'
        if y<0 and xx<=face+(1 if t>1 else 0) and t<.65*H and y<-.32*(w-xx*.43):
            c='skin' if xx<face and t>0 else 'skin3'
            if x<0 and xx>=face-1:c='skin2'
            if t==0:c='skin3'
            if t>=eyes+3:c='skin3'
        if t==0 and abs(x)<4 and y<0:c='skin'
        m.p[x,y,z]=c
    # A flat forehead plane gives eyes exactly their intended pixel footprint.
    depth=round(.78*w)
    for t in range(2,eyes+(5 if d else 4)):
        half=min(m.rows[t]-1,face)
        for x in range(-half,half+1):
            color='skin3'if x==-half or t>=eyes+3 else'skin'
            m.box(x,x,-depth,-depth+2,n+t,n+t,color)
    for s in (-1,1):
        m.orb(s*(w-1),-1,n+eyes,1.58 if d else 1.1,1.85,2.3 if d else 1.45,'skin2')
        # Low tapered side locks and displaced rear layers.
        if hair not in ('CROP','TUFT'):
            bottom=n-3 if hair=='KNOT' else n-1
            m.path([(s*(w-2),0,n+eyes+3,2.,2.5,2.),
                    (s*w,1,n+eyes,1.6,2.2,1.8),(s*(w-1),2,bottom+1,1.1,1.52,1.4),(s*(w-2),2,bottom,.4)],'h1')
        if hair in ('BOB','KNOT','WAVE'):
            for a in range(2):
                x=s*(w-4-a*3)
                end=n-3-(1 if a==0 else 0) if not q else n-1
                m.path([(x,w*.52,n+eyes+1,2.34),(x,w*.53,end,1.26),(x-s,w*.52,end-1,.5)],'h1')
        if hair in ('TUFT','CROP'):
            m.path([(s*(w-1),0,n+H*.56,1.52),(s*(w+1),0,n+H*.55,.76)],'h1')
            m.path([(s*(w-3),2,n+H*.69,1.2),(s*w,1,n+H*.8,.3)],'h2')
    # Fringe stops vary by lock. Ribbon and crown highlights follow its sweep.
    for x in range(-w+1,w):
        u=x/w
        if hair=='CURL':
            low=.555-.225*abs(u)+.119*math.sin(7.3*u+.92)-.045*u
        elif hair=='WAVE':
            low=.53-.175*math.cos(7.*u-.62)-.08*u
        elif hair=='BOB':
            low=.485-.17*math.cos(u*6.9-.9)-.09*u
        elif hair=='KNOT':
            low=.52-.193*math.cos(6.6*u+.74)+.036*u
        else:low=.386-.104*math.cos(12.4*u+.71)-.036*math.cos(5*u)
        low=round(H*low)
        if abs(x)>=w-2:low=eyes-(1 if q else 2)
        elif .232<abs(u)<.59:low=max(min(low,eyes+5 if q else eyes+9 if d else eyes+4),eyes+2)
        elif .59<=abs(u)<.83 and not d:low=min(low,eyes+1)
        elif abs(u)<=.18:low=max(eyes if not q else eyes+2,low-1)
        high=min(H-1,round(H*(.975-.23*u*u)))
        for j in range(max(0,low),high+1):
            if abs(x)>m.rows[j]:continue
            y=-round(w*(.917-.25*u*u))+round(max(0.,(j/H-.61))*w*.79)
            c='h3'
            if j==low:c='h5' if j<eyes+4 else'h0'
            elif j==low+1 or j/H<.48:c='h1'
            elif j/H<.62:c='h2'
            if j-low>=2 and (x+int(j*.19))%(6 if d else 5)==0 and j<H*.75:c='h2'
            m.box(x,x,y,-2,n+j,n+j,c)
    # Silhouette details are volumes at the temples.
    for s in (-1,1):
        if hair in ('TUFT','CROP'):continue
        end=n+(1 if hair!='KNOT'else -1)
        m.path([(s*(w-2),-depth+1,n+eyes+4,1.24 if not d else 1.88),
                (s*(w-1),-depth+1,n+eyes,1.3),(s*(w-1),-depth+1,end+2,1.),
                (s*(w-2),-depth,end,.15)],'h1')
    m.skin()
    for s in (-1,1):
        c0=n+round(.684*H)
        for u,v,length in ((.43,.04,2 if not d else 3),(.66,-.026,1 if not d else 2)):
            xx=round(w*u)*s
            zz=c0+round(v*H)+int(s==1)
            for k in range(length):
                m.draw(xx+s*k,zz-k//2,'h4')
            m.draw(xx,zz-1,'ht')
        if d:
            m.line([(s*2,n+H-2),(s*5,n+H-3),(s*8,n+H-5)],'h2')
            m.line([(s*8,n+13),(s*9,n+10),(s*9,n+6)],'h6')
        for p in (-1,1):
            m.draw(s*(w-2),n+eyes+1+p,'h0')
        for x in range(1,4 if not d else 5):
            m.draw(s*x,c0+int(x==1),'h3',True)
        m.line([(s*(w-3),c0-2),(s*(w-4),c0-4)],'h3',True)
        m.line([(s*(w-5),n+5),(s*(w-4),n+2)],'h0',True)
    top=n+H-1
    # Alternate wide and narrow locks; angular reflected highlights emphasize the part.
    for x in range(-w+1,w):
        u=x/w;z=n+round(H*(.694-.118*abs(u)+.049*math.cos(8*u+.4)))
        if (x%5 and d or x%4==1 and q) and abs(u)<.8:
            m.draw(x,z,'ht')
        if d and 0<abs(x)<9:
            length=(4,3,6,1,2,5,2,1,2)[abs(x)]
            if abs(x) in (2,5,8):
                m.line([(x-(1 if x>0 else -1),top-2),(x,top-4),(x+(1 if x>0 else -1),top-length-3)],'h2')
        if q and x in (-6,-4,3,6):m.draw(x,z,'h4')
    for s in (-1,1):
        if hair in ('TUFT','CROP','BOB','WAVE','KNOT'):
            z=n+round(H*.65)
            m.path([(s*(w-2),1,z,1.8),(s*(w+1),1,z-3,1.12),(s*(w+2),2,z-4,.3)],'h2')
            if hair in ('TUFT','CROP'):
                m.path([(s*(w-1),0,z+1,1.12),(s*(w+2),0,z+2,.39)],'h1')
                m.path([(s*(w-1),3,z-3,1.16),(s*(w+1),4,z-5,.46)],'h1')
    if hair in ('TUFT','CROP'):
        m.path([(-1,0,n+H-2,1.),(0,1,n+H+1,.53),(2,1,n+H+2,.44),(3,1,n+H+2,.48)],'h1')
        m.path([(1,-1,n+H-2),(3,-2,n+H),(6,-2,n+H)],'h5')
    paintface(m,expression,hair)
    hairshape(m,hair,hat)

def paintface(m,emotion,hair):
    n=m.neck;d=m.detail;q=m.little
    mid=5 if d else 4
    for s in (-1,1):
        shut=emotion in ('JOY','CLOSED') or (emotion=='WINK' and s>0)
        x=4 if d else 3 if q else 2
        z=n+mid
        if not q:
            m.line([(s*x,z+1),(s*(x+1),z+1),(s*(x+2),z+1)],'line')
        if shut:
            m.line([(s*x,z-1),(s*(x+1),z),(s*(x+2),z-1)],'line')
            if not q:m.line([(s*x,z+1),(s*(x+2),z+1)],'skin3')
        elif d:
            m.stamp2(s*(x-1),z+2,[' llll','wlbbl','wsedw','wsttw',' ppw '],
                     dict(l='edge',w='white',b='eye0',s='eye1',e='eye0',d='eye1',t='eye2',p='skin3'),s)
            m.draw(s*(x+1),z+1,'white')
            m.draw(s*(x+3),z+2,'edge')
        elif q:
            m.stamp2(s*x,z+1,['dd','db','bt'],dict(d='line',b='eye0',t='eye1'),s)
        else:
            m.draw(s*(x+1),z,'paper')
            m.draw(s*x,z,'eye0');m.draw(s*x,z-1,'eye1')
            m.draw(s*(x+1),z-1,'white')
        m.draw(s*(x+2),z-2,'cheek')
        if q:m.draw(s*(x+1),z-2,'skin3')
        if q or d:m.draw(s*(x+3),z-2,'skin2')
    if emotion in ('WINK','JOY','SING'):
        m.draw(0,n+1,'lip')
        if d or q:m.draw(-1,n+1,'lip')
        if d:m.draw(0,n+2,'lip')

def hairshape(m,hair,hat):
    w=m.h;n=m.neck;top=n+len(m.rows)-1;q=m.little;d=m.detail
    mid=(top+n)//2; b=m.du
    if hair=='CURL':
        # Each corkscrew sweeps into and then away from the forehead.
        for s in (-1,1):
            a=w+2
            bot=n-(4 if q else 11 if d else 5)
            highs=(top-4,mid+3,mid-1,n+2,n,bot+2,bot)
            coords=[(s*(w-2),1,highs[0],1.7),(s*(a+1),3,highs[1],3.6 if d or q else 2.95),
                    (s*(a+2),2,highs[2],3.1 if d or q else 2.55),(s*a,-1,highs[3],2.32 if d else 1.8),
                    (s*a,0,highs[4],1.9),(s*(a+2),1,highs[5],1.38 if d else 1.1),(s*a,0,bot,.25)]
            m.path(coords,'h2')
            m.path([(x,y-1,z,max(.2,r*.69)) for x,y,z,r in coords],'h3')
            m.path([(s*(w+1),1,mid-1,1.02),(s*(a+3),0,mid+2,.39)],'h4')
            m.path([(s*(a+2),-1,n+4,.74),(s*(a-1),-2,n+2,.5)],'h1')
            m.path([(s*(a-1),-1,n,.58),(s*(a+2),0,bot+3,.7)],'h1')
            m.path([(s*(w-1),0,mid+2,1.25),(s*(w+1),-2,mid+5,1.65),(s*(w+2),-1,mid+3,.56)],'a1')
            m.orb(s*w,-3,mid+4,1.25,1.21,1.52,'paper')
            m.v(s*w,-4,mid+4,'gold')
    if hair=='KNOT':
        for s in (-1,1):
            a=w-1
            m.path([(s*(w-3),0,top-4,2.),(s*a,0,top-1,2.27 if w>9 else 1.76),
                   (s*(a-1),1,top+1,1.3 if w>9 else .74)],'h2')
            m.path([(s*a,-1,top-2,1.23),(s*(a-1),-1,top,1.43),(s*(a-2),0,top+1,.6)],'h3')
            m.path([(s*a,-1,top-3,.9),(s*(w-3),-2,top-2,.75)],'c1')
            m.path([(s*(w-1),1,top-4,1.4),(s*(w+1),2,mid+2,1.67),(s*(w+2),1,mid+1,.37)],'h2')
            m.path([(s*(w-3),3,n+1,1.7),(s*(w-2),4,n-4,1.55),(s*w,3,n-(5 if q else 7),.3)],'h2')
        m.path([(w-1,-1,top-4,1.16),(w+1,0,mid+1,.81),(w,2,n+1,.83),(w+2,2,n-2,.35)],'c1')
        m.path([(w,0,mid+1),(w+1,0,n+2),(w+2,1,n)],'c3')
        m.orb(-w+1,-3,n+3,1.1,1.,1.,'aqua')
        m.path([(-w+1,-3,n+2),(-w+1,-3,n)],'aqua')
    if hair=='WAVE':
        # Low falling braid. It stays with the head, in front of the train.
        count=3 if q else 8 if d else 5
        for i in range(count):
            x=-w//2+i%2
            m.orb(x,w*.75,n-i*(5 if d else 3),3.12 if d else 2.16,2.,3.35 if d else 2.2,'h2' if i%2 else 'h1')
        m.orb(x,w*.75,n-count*(5 if d else 3)+1,1.71,1.7,1.5,'a1')
        for s in (-1,1):
            for i in range(3):
                m.path([(s*(w-2),-1,n+4,1.82),(s*(w+1),0,n+3-i,1.23),
                        (s*(w+5-i),1+i,n+4-i*2,.4)],'silver' if i==1 else 'paper')
            m.orb(s*(w-2),-3,n+3,1.25,1.4,1.27,'paper')
            m.v(s*(w-2),-4,n+3,'gold')
        m.path([(-1,-1,top-2,1.2),(-2,0,top+1,.7),(0,0,top+2,.33)],'h1')
    if hat=='CAP':
        R=round(w*.81)
        for k in range(-4,3):
            r=R-(abs(k)*.72 if k>0 else 0)
            m.oval(0,1,k+top,r,(.74*r),('a1' if k<=-1 else'paper'),2.4)
        m.path([(-R,-2,top-2,1),(0,-round(R*.73),top,1),(R,-2,top-2,1)],'paper')
        m.path([(-R,-3,top-3),(0,-round(R*.73)-1,top-1),(R,-3,top-3)],'a1')
        m.orb(0,-round(R*.73)-1,top+1,1.7,1.,2.18,'a0')
        m.flower(0,-round(R*.73)-2,top+1,2 if d else 1)
        m.v(0,-round(R*.73)-2,top+3,'gold')
    if hat=='HALO':
        R=round(w*.65)
        p=[]
        for j in range(97):
            a=2*math.pi*j/96
            x=R*math.cos(a)
            z=top+4-round(x*.18)+.6*math.sin(a)
            y=R*math.sin(a)
            p.append((round(x)+1,round(y),round(z)))
        for j in range(96):
            m.path(p[j:j+2],'brass' if j<46 else'gold')
        m.flower(2,-R-1,top+4,1)
        m.v(1,-R-1,top+5,'star')
        m.v(3,-R-1,top+5,'star')
    if hat in ('HALO','FLOWER','STAR'):
        s=1 if hat in ('HALO','STAR') else -1
        x=s*round(w*.63);z=mid+(3 if d else 2)
        y=m.f.get((x,z),-round(w*.7))-1
        m.path([(x-s,y+1,z+1),(x+s*2,y,z-2)],'gold'if hat!='STAR'else'leaf')
        if d:
            for xx,zz in [(1,1),(-1,1),(-1,-1),(1,-1)]:m.v(x+xx,y, z+zz,'brass' if hat!='STAR'else 'silver')
        m.flower(x,y-1,z,2 if d else 1,hat!='STAR')
        m.v(x,y-1,z,'paper')
        if hat=='FLOWER':
            m.v(x+s*2,y,z+1,'star')
            m.v(x+s*2,y,z,'cream')
            m.v(x+s*2,y,z-2,'gold')

def legs(m,s,fit):
    m.choose('footL' if s<0 else 'footR')
    h=m.hem;q=m.little;d=m.detail
    w=2.78 if d else 1.42 if q else 1.49
    p=abs(pivots(m.cut)['footR'][0])
    boot=fit in ('PETAL','COAT','SAILOR','SCARF')
    pants=fit in ('SCARF','COAT')
    shaft=(1 if q else 9 if d else 3) if boot else (1 if q else 5 if d else 2)
    for z in range(m.hip+1):
        r=w+(.87 if z<shaft or pants or z>=h else .41 if d and z>h-8 else 0)
        if d and not pants and shaft-2<=z<=shaft:r+=.34
        x=s*p
        if z==0:c='edge'
        elif z<shaft:c='a0' if boot else'paper'if fit=='WAVE'else'silver'
        elif z==shaft:c='a1' if boot else'c0'
        elif pants:c='a0' if z<shaft+3 else 'a1'
        elif z>=h-1:c='skin2'if fit in ('WAVE','SAILOR')else'silver'
        elif fit=='SAILOR':c='skin'if z>h-4 else'sock'
        elif fit=='WAVE':c='skin'
        else:c='sock'
        toe=max(0,1-z/(3.8 if d else 1.75))
        m.oval(x+round(s*toe*.63),-toe*w,z,r,w*(1.17+toe*.97),c,2.79)
    m.skin()
    if q:
        m.draw(p*s,1,'a2'if boot else 'paper');return
    if pants:
        for j in range(2 if d else 1):
            m.line([(s*(p-2),m.hip-2-j),(s*(p-1),m.hip-7-j),(s*(p-2),shaft+1)],'a0')
        m.line([(s*(p+1),m.hip-3),(s*(p+2),m.hip-11),(s*(p+1),shaft+1)],'a2')
        m.line([(s*(p-2),shaft+2),(s*(p+3),shaft+3)],'a0')
    else:
        m.line([(s*(p+round(w)),h-2),(s*(p+round(w)),shaft+1)],'skin3' if fit=='WAVE'else'warm')
        m.line([(s*(p-round(w)),h-3),(s*(p-round(w)),shaft+1)],'skin2' if fit=='WAVE'else'silver')
    m.draw(p*s,1,'a2' if boot else'c2')
    if d and not pants:
        m.line([(p*s-s,h-3),(p*s-2*s,h-8),(p*s-s,shaft+1)],'skin3' if fit=='WAVE'else'silk')
        m.line([(p*s-2,1),(p*s+1,1)],'a1' if boot else 'cool')
    if fit in ('PETAL','BELL'):
        m.draw(p*s,shaft,'gold')
        m.draw(p*s,shaft-1,'star')
        if d:
            m.stamp2(p*s-2,shaft+1,['  S  ',' GGG ','AGSGA','  G  ','  S  '],dict(S='star',G='gold',A='a2'))
            m.line([(s*(p-2),2),(s*(p+2),2)],'a1' if boot else'silver')
            if s==1 and fit=='PETAL':
                for a in range(-3,4):m.draw(p*s+a,shaft+5,'line')
    if fit=='WAVE':
        for i in range(1 if not d else 2):
            a=round(w)
            y=shaft+(a+1)*i
            m.line([(p*s-a,y),(p*s+a,y+a+1)],'paper')
            m.line([(p*s+a,y),(p*s-a,y+a+1)],'sock')
        m.line([(s*(p-round(w)),1),(s*(p+round(w)),1)],'c1')

def sleeves(m,s,fit):
    m.choose('armL' if s<0 else'armR')
    d=m.detail;q=m.little;h=m.hip;n=m.neck
    z1=n-(4 if d else 1 if q else 2);z0=h+(1 if q else -1 if d else 0)
    r=3.28 if d else 1.58
    long=fit in ('COAT','SCARF','SAILOR')
    for z in range(z0-1,z1+1):
        t=(z1-z)/max(1,z1-z0)
        x=round(s*(m.sw+(m.arm-m.sw)*min(1,t)))
        y=-round(t*2) if d else -1
        c='paper'
        width=r*(.77 if t<.15 else 1.1 if t<.82 else .91)
        if fit=='PETAL':
            c='c2' if t<.49 else'paper' if t<.82 else'a0'
            if t<.27:width*=1.12
        if fit=='BELL':
            c='paper' if t<.72 else'a1'if t>.8 else'gold'
            if t>.36:width*=1.14
        if fit=='WAVE':
            c='skin' if t<.73 else'paper'
            if s<0 and .16<=t<.31:c='c1'
            width=r*.68
        if long:
            c=('c2'if fit=='COAT'else'paper') if t<.89 else 'c0' if fit=='SAILOR' else'c1'
            if .35<t<.95:width*=1.24
        if z<=z0:c='a0' if fit=='PETAL' else'skin';width=r*.64
        m.oval(x,y,z,width,width*.98,c)
    m.skin()
    for x,z in list(m.f):
        p=m.f[x,z];c=m.p[x,p,z]
        t=(z1-z)/max(1,z1-z0)
        tr=(m.sw+(m.arm-m.sw)*min(1,t))
        if abs(x)<tr-r*.29 or abs(x)>tr+r*.76:
            k=dict(paper='silver' if fit=='BELL'else 'warm',skin='skin3',c2='c1',a1='a0',a0='line').get(c,c)
            m.draw(x,z,k)
        if d and (abs(x)-tr)*s<.75 and int((z+abs(x)*.78))%8==0 and .12<t<.76:
            m.draw(x,z,dict(paper='silver',skin='skin3',c2='c3').get(c,c))
    if fit in ('BELL','PETAL'):
        z=z0+round((.18 if fit=='BELL' else .66)*(z1-z0))
        x=round(s*(m.arm-(m.arm-m.sw)*(z-z0)/max(1,z1-z0)))
        m.draw(x,z,'gold')
        if d:
            m.stamp2(x-2,z+2,['g   g',' g g ','  s  ',' g g ','g   g'],dict(g='gold',s='star'))
    if fit=='WAVE' and s<0:
        m.orb(-m.sw-1,-3,z1-(3 if d else 1),1.28,1.03,1.23,'c0')
        m.v(-m.sw-1,-4,z1-(3 if d else 1),'gold')

def torso(m,fit):
    m.choose('body')
    d=m.detail;q=m.little;h=m.hip;n=m.neck;f=m.hem
    short=fit in ('SCARF','COAT')
    w=7 if d else 4 if q else 3
    skirt=11 if d else 5
    gem=h+(7 if d else 2 if q else 3)
    for z in range(h if short else f,n+2):
        if z>=n-1:
            m.oval(0,0,z,2.42 if d else 1.43,2.12 if d else 1.33,'skin2')
            continue
        if z<=h:
            t=(h-z)/max(1,h-f)
            r=w+(skirt-w)*(t**.74)
            c='a1'if fit in ('PETAL','SAILOR','COAT')else'paper'
            if z==f:c=dict(PETAL='gold',BELL='a1',WAVE='c2',SAILOR='c2').get(fit,'a0')
            if z==f+1 and d and fit=='BELL':c='a0'
        else:
            t=(z-h)/(n-h)
            r=w*(.91+.20*math.cos((t-.78)*math.pi*2))
            if q:r=max(r,3.52)
            c=dict(PETAL='a1',COAT='a0',WAVE='skin' if t<.46 else'paper').get(fit,'paper')
            if z==h+1 and not short:c='c1'if fit in ('SAILOR','BELL','WAVE') else 'c2'
        m.oval(0,0,z,r+.28,min(w*.88,r*.83)+.45,c,2.65)
    m.skin()
    for x,z in list(m.f):
        r=abs(x)
        if z<n-1 and (x<0 and (x-1,z) not in m.f or x>0 and (x+1,z) not in m.f):
            for back in (True,False):
                c=m.p[x,(m.b if back else m.f)[x,z],z]
                m.draw(x,z,dict(paper='silver',skin='skin3',a1='a0',c1='c0',c2='c1').get(c,c),back)
    # Pleats, wrap fronts and paired piping are drawn on the solid surface.
    for s in (-1,1):
        if not short:
            for back in (False,True):
                a=2 if d else 1
                pen='a0' if fit in ('PETAL','SAILOR') else'silver'
                if fit=='WAVE':pen='c3'
                m.line([(s*a,h),(s*(a+1),f+1)],pen,back)
                if not q:
                    m.line([(s*(w-2),h),(s*(skirt-2),f+1)],pen,back)
                    if d:
                        m.line([(s*(w-3),h-3),(s*(skirt-4),f+1)],'a2' if fit in ('PETAL','SAILOR')else'warm',back)
        if fit=='PETAL':
            m.line([(s*w,n-3),(s*(w-1),n-5),(s*w,gem)],'c2')
            m.line([(s*w,n-2),(s*(w-2),n-4),(0,n-5)],'gold')
            m.line([(s*w,gem+1),(0,gem-1)],'c3')
            m.line([(s*(w+1),h+1),(0,gem)],'c2',True)
            if not q:
                m.line([(0,gem-1),(s*(w-2),h),(s*(skirt-1),f+1)],'h3')
                m.line([(s*(w-1),gem-2),(s*(skirt-2),f+2)],'c2',True)
            if d:
                m.line([(s*(w-2),h-3),(s*6,f+3),(s*5,f+2),(s*3,f+3)],'a2')
                m.line([(0,f+4),(s*2,f+1),(s*7,f)],'gold')
        elif fit in ('BELL','SAILOR'):
            a=gem+1 if q else n-(8 if d else 4)
            m.line([(s*w,n-2),(s*2,a),(0,a-1)],'a1')
            m.line([(s*w,n-3),(0,a-2)],'c2',True)
            m.line([(0,a-1),(s*(w-1),a),(s*(w-2),a-2),(0,a-1)],'c1')
            if not q:m.line([(0,a-1),(s,h+2)],'c2')
            if d:
                m.line([(s*(w-1),n-4),(s*2,n-7)],'gold')
                m.line([(s*(w-1),a-3),(s*2,a-1),(s*(w-2),a-1)],'a0')
            if fit=='BELL' and not q:
                for x in range(1,skirt,3 if d else 2):m.draw(x*s,f+2,'gold')
        elif fit=='WAVE':
            m.line([(s*(w-1),n-3),(0,gem+1)],'c1')
            m.line([(s*(w-1),gem+2),(0,gem)],'c3')
            m.line([(s*w,h),(0,h+1)],'gold')
            m.line([(s*(w-1),n-3),(0,gem+1)],'c2',True)
            m.line([(s*w,h),(0,h+1)],'a2',True)
    if d:
        for s in (-1,1):
            if fit=='WAVE':
                m.line([(s*w,n-6),(s*4,gem+4),(s,gem+1)],'c3')
                m.line([(s*6,n-8),(s*6,gem+2),(s*3,gem+1)],'silver')
                m.line([(s*5,h+2),(s*2,h+1)],'silver')
                m.line([(s*2,n-2),(0,n-5)],'brass')
                m.line([(s*2,gem-1),(s*6,gem+1)],'c1')
                m.line([(s*3,h-2),(s*7,h-5),(s*11,f+1)],'c3')
                m.line([(0,n-7),(s*2,n-8),(0,n-9)],'c2')
            if fit=='BELL':
                m.line([(s*6,n-4),(s*3,n-4),(0,n-3)],'a1')
                m.line([(s*5,n-5),(s*3,n-5),(0,n-4)],'gold')
                m.line([(s*5,n-8),(s*4,n-10),(s*4,gem)],'silk')
                m.line([(s*6,h+4),(s*3,h+2),(0,h+3)],'a1')
                m.line([(s*3,gem+3),(s,gem-2)],'c3')
                m.draw(0,n-3,'c3')
                m.draw(0,n-4,'a0')
                m.line([(s*9,f+1),(s*8,f+3),(s*7,f+2)],'gold')
            if fit=='PETAL':
                m.line([(s*4,n-3),(s*2,n-6),(s*4,n-7)],'c3')
                m.line([(s*6,n-6),(s*5,n-10),(s*2,n-12)],'a2')
                m.line([(s*4,n-9),(s*3,n-10)],'a2')
                m.line([(s*2,n-3),(s,n-4),(s*2,n-6)],'silver')
                m.line([(s*2,gem-4),(0,h-1),(s*2,h-4)],'h2')
                m.line([(s*6,h-4),(s*5,f+5),(s*8,f+3)],'a0')
                m.line([(s*4,gem),(s*6,gem+2)],'silver')
    if fit=='WAVE':
        m.line([(-w,h+1),(w+1,h-(4 if d else 2))],'c2')
        m.line([(-w,h),(w+1,h-(5 if d else 3))],'c3')
        a=m.f.get((-w,h),-1)
        m.flower(-w,a-2,h,2 if d else 1)
        m.v(-w,a-3,h,'brass')
        if d:
            for xx,zz in ((-1,-1),(-1,1),(1,1),(1,-1)):m.v(-w+xx,a-3,h+zz,'gold')
        if not q:m.draw(0,gem+1,'gold')
    if fit=='PETAL':
        m.line([(0,n-2),(0,gem)],'gold')
        m.draw(0,n-3,'paper')
        if d:
            m.stamp2(-3,gem+3,['   G   ','  GSG  ',' GsBsG ','GfBABfG',' GaBaG ','  GsG  ','   G   '],
                dict(G='gold',S='star',s='silver',A='aqua',B='c3',a='brass',f='h4'))
            m.line([(0,n-3),(0,n-5)],'white')
        m.draw(0,gem,'aqua');m.draw(0,gem-1,'star')
        if d:
            m.draw(1,gem,'aqua');m.draw(-1,gem,'leaf')
        if not q:m.draw(0,gem+1,'paper')
    if fit=='BELL':
        m.line([(-w,gem+1),(w,h-1)],'a1')
        m.draw(0,n-(4 if q else 9 if d else 5),'gold')
        if d:
            for z in (h-1,h-5,h-8):
                m.stamp2(-5,z,[' SsG','sGS '],dict(s='gold',G='brass',S='cream'))
    if fit=='SCARF':
        for z in range(n-3,n+1):m.oval(0,0,z,w+1,w*.92,'c1' if z==n-3 else'c2')
        m.path([(1,-w,n-2,1.12),(2,-w,n-5,.89)],'c2')
    if fit=='COAT':
        m.line([(-w,n-5),(0,n-10),(w,n-5)],'gold')
        m.line([(-w,gem),(0,gem-3),(w,gem)],'a2')
        for s in (-1,1):
            m.path([(s*(w-2),-3,n-2,2),(s*(w-1),-5,gem,2.4),(s*w,-6,h-5,2.4),(s*(w+2),-4,h-10,1.4)],'c2')
            m.path([(s*(w-2),-5,n-2),(s*(w-3),-7,gem),(s*(w-2),-8,h-5)],'c3')
        m.line([(-w,h+2),(w,h+1)],'a0')

def trim(m,fit):
    m.choose('trail')
    h=m.hip;f=m.hem;n=m.neck;d=m.detail;q=m.little
    w=7 if d else 4 if q else 3
    if fit in ('PETAL','WAVE','COAT'):
        k=fit=='WAVE';j=fit=='COAT'
        z1=h if k else n-3 if j else h+3
        z0=max(1,round(f*(.28 if k else .63)))
        for z in range(z0,z1+1):
            t=(z1-z)/(z1-z0)
            R=w+round((8 if d else 4)*t)+(3 if d else 1)
            depth=w+round(t*w*.72)
            for x in range(-R,R+1):
                xw=abs(x)/R
                if t>.63+.33*xw+.056*math.cos(x*.9) and not j:continue
                if t>.95 and xw<.38 and j:continue
                y=depth-round((w+2)*xw**2)
                c=('c0'if t>.75 else 'c1' if t>.54 else 'c2' if t>.3 else'c3' if t>.17 else 'paper') if k else'c1'if j else'a0'
                if xw>.88:c='c2' if j or not k else'a2'
                if .73<xw<.83:c='c3' if j else 'c3' if k else'gold'
                if .46<xw<.6:c='c1' if k else'c0'
                m.box(x,x,y-1,y,z,z,c)
        if not j:
            m.orb(0,w+1,h+.5,1.8,1.1,1.61,'gold')
            m.v(0,w+2,h,'aqua')
    if fit in ('BELL','SAILOR'):
        m.choose('body')
        s=1 if fit=='BELL'else -1
        x=s*(w+1);z=h-1
        y=-round(w*.9)
        a=2 if d else 1;b=3 if d else 1
        m.box(x-a,x+a,y-1,y+1,z-b,z+b,'brass'if fit=='BELL'else'a0')
        m.box(x-a,x+a,y-2,y-1,z-b+1,z+b-1,'a1')
        if fit=='BELL':
            m.v(x,y-3,z,'gold')
            if d:m.flower(x,y-3,z)
        else:m.v(x,y-3,z+1,'gold')
    if fit=='SCARF':
        m.box(-w+1,w-1,w-1,w+2,h-1,n-3,'a0')
        m.box(-w+2,w-2,w+3,w+3,h,n-4,'a1')
        m.box(-w+1,w-1,w+3,w+3,n-4,n-3,'a2')
        m.v(0,w+4,n-4,'gold')

def figure(cut,hair,outfit,hat,expression='OPEN'):
    m=Mini(cut)
    for s in (-1,1):
        legs(m,s,outfit)
        sleeves(m,s,outfit)
    torso(m,outfit);trim(m,outfit);head(m,hair,hat,expression)
    return m.parts
