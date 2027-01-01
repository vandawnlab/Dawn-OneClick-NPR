# SPDX-License-Identifier: GPL-3.0-or-later
"""Custom brush functions for a moving specular lobe. Continuous 2D shapes in
head space, not a pattern multiplied onto the diffuse map. Each row describes
a hand-placed wedge with a different leading edge, crest and tail."""
import bpy
import numpy as np
from . import portrait,tune,headframe
from .shaders import put
VERSION='ink-brush.6b'
# pen start, end, base rise, tilt, maximum pressure, edge type, intensity
PENS=(
(.012,.064,-.21,.23,.15,3,.63),(.071,.093,-.10,.06,.27,0,.86),
(.103,.175,.08,.09,.49,1,.89),(.178,.189,.15,-.16,.38,2,.7),
(.199,.211,-.16,-.19,.16,0,.84),(.211,.256,-.13,.18,.53,3,1.),
(.249,.264,.25,-.23,.29,2,.88),(.273,.311,.18,-.19,.32,0,.96),
(.315,.327,-.18,.16,.56,2,.93),(.329,.398,.07,.08,.62,1,.95),
(.393,.409,.04,-.41,.30,2,.96),(.418,.441,-.12,-.05,.40,0,.83),
(.452,.46,-.3,.02,.22,2,.94),(.461,.483,-.05,.15,.43,3,.97),
(.487,.551,.10,-.11,.57,1,.97),(.546,.566,.35,-.35,.28,2,.85),
(.57,.589,-.08,.17,.25,0,.7),(.592,.626,.18,-.24,.48,3,.76),
(.63,.689,-.15,.13,.56,1,.98),(.69,.706,-.06,.1,.27,2,.92),
(.715,.734,.08,.11,.28,3,.85),(.738,.797,.02,-.19,.49,1,.9),
(.794,.811,-.16,.18,.35,2,.8),(.822,.853,-.14,.07,.29,0,.91),
(.861,.914,.12,-.11,.5,3,.9),(.933,.944,-.23,-.14,.22,2,.96),
(.95,.99,-.02,.18,.24,1,.73))
def field(style,w=1536,h=256):
    # RGB holds the core, the tiny pickup strokes, and the sheen beneath.
    x=(np.arange(w,dtype=np.float32)+.5)[None,:]/w
    y=((np.arange(h,dtype=np.float32)+.5)[:,None]/h-.5)*3.7
    if style=='RIBBON':x=1.-x
    y=y-.128*np.sin(15.2*x+.71)-.045*np.cos(32.*x-.22)
    u=x+y*(.0069*np.cos(18.*x-.31)+.008*np.sin(9.*x-.7))
    buf=np.zeros((h,w,3),np.float32)
    def stroke(a,b,base,slope,size,kind,intensity,channel=0):
        t=np.clip((u-a)/(b-a),0.,1.)
        if kind==0: # sharply pointed lozenge
            hi=np.minimum(t*1.74,(1.-t)*2.34)
            lo=np.minimum(t*2.63,(1.-t)*1.61)*.79
        elif kind==1: # broad stroke, chisel ending in a small fork
            hi=np.minimum(np.sqrt(t*4.27),np.minimum(1.-.32*t,(1.-t)*6.4))
            hi-=np.maximum(0.,1.-np.abs(t-.718)*10.7)*.44
            lo=np.minimum(1.01-.31*t,np.minimum(t*1.91,(1.-t)**.47*1.83))
            lo-=np.maximum(0.,1.-np.abs(t-.293)*7.1)*.57
        elif kind==2: # short rake or splinter
            hi=np.minimum(t*5.61,(1.-t)*1.23)
            lo=np.minimum(np.sqrt(t*3.4),(1.-t)*1.75)
        else: # pressure build-up and long release
            hi=np.minimum((1.-t)**.52*1.19,t*3.7)
            lo=np.minimum(t**.57*1.14,(1.-t)*4.)
            lo-=np.maximum(0.,1.-np.abs(t-.669)*7.85)*.57
        q=y-(base+slope*(t-.5)+.065*np.sin(t*3.14159))
        height=np.minimum(hi*size-q,lo*size+q)
        side=np.minimum((u-a),(b-u))*65.
        edge=np.minimum(height,side)
        v=intensity*np.clip(edge/.048+.5,0.,1.)
        np.maximum(buf[:,:,channel],v,out=buf[:,:,channel])
    variety=PENS
    if style=='RIBBON':
        variety=PENS[:5]+(
            (.204,.262,-.03,.21,.38,3,.64),(.264,.284,.04,.23,.39,2,.74),
            (.296,.304,.16,.24,.27,0,.9),(.309,.338,-.014,.43,.46,2,.7),
            (.334,.402,.11,-.1,.53,3,.97),(.409,.428,-.12,.19,.26,0,.6),
            (.439,.459,.08,.17,.35,2,.91),(.453,.553,.057,-.06,.508,1,.94),
            (.57,.58,-.23,-.32,.16,0,.89),(.583,.61,.004,.31,.4,3,.77),
            (.629,.648,.153,.23,.165,0,.86),(.65,.753,.08,-.28,.57,1,.91),
            (.75,.776,-.17,-.12,.29,2,.77),(.787,.805,-.15,.083,.264,3,.9),
        )+PENS[22:]
    if style=='ARCH':
        variety=PENS[:8]+(
            (.312,.327,-.31,.18,.23,2,.76),(.327,.398,.053,.12,.58,1,.93),
            (.401,.416,.16,-.24,.31,2,.83),(.422,.439,-.17,-.04,.32,0,.85),
            (.448,.455,-.278,.02,.182,2,.80),(.466,.478,-.13,.15,.284,2,.77),
            (.48,.565,.085,-.125,.537,3,.96),(.557,.574,.28,-.34,.19,2,.76),
            (.58,.607,-.18,.14,.305,0,.96),(.616,.637,.22,-.24,.38,2,.91),
        )+PENS[18:]
    for i,(a,b,r,s,p,k,val) in enumerate(variety):
        if style=='FEATHER':
            p*=.77
            if b-a>.048 and i%2==0:
                stroke(a,(a+b)*.5-.001,r+.024,s*.35,p*.79,2,val)
                a=(a+b)*.5+.002
            if i%4==1:stroke(a-.009,a-.004,r-.26,-.09,p*.47,2,.89,1)
        elif style=='RIBBON' and b-a>.022:
            a-=.0023;b+=.0023;p*=.89
            s*=.56
        stroke(a,b,r,s,p,k,val)
    for a,b,r,s,p in ((.136,.163,.61,.09,.061),(.173,.18,.67,-.05,.080),
                      (.226,.254,-.62,.15,.063),(.279,.308,.50,-.1,.053),
                      (.364,.394,.67,.01,.082),(.398,.405,.67,.05,.063),
                      (.443,.451,-.4,.12,.074),(.475,.507,.62,.14,.066),
                      (.503,.539,-.47,-.068,.059),(.568,.58,.254,.08,.071),
                      (.614,.629,.48,.13,.044),(.652,.697,-.564,-.09,.067),
                      (.708,.716,.136,-.06,.075),(.774,.81,.51,-.2,.066),
                      (.863,.885,-.363,.122,.053)):
        stroke(a,b,r,s,p,0,1.,1)
    # Mellow falloff under the dry brush. Never darkens the source colour.
    buf[:,:,2]=np.exp(-(y/.77)**2)*(.60+.21*np.sin(u*43)+.19*np.sin(u*95.))
    return buf

def brush(style):
    code=VERSION+style
    img=next((im for im in bpy.data.images if not im.library and im.packed_file and im.get('_di_pen')==code),None)
    if img:return img
    from .sdf2 import encode_png
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory(prefix='di-stroke-') as temp:
        path=Path(temp)/'pen.png'
        path.write_bytes(encode_png(field(style)))
        img=bpy.data.images.load(str(path),check_existing=False)
        try:
            img.name='DI · 手绘笔触 / '+{'ARCH':'弧光','FEATHER':'碎羽','RIBBON':'绸光'}[style]
            img.colorspace_settings.name='Non-Color'
            img.pack()
            if not img.packed_file or tuple(img.size)!=(1536,256):raise ValueError('高光笔触未能打包')
            img['_di_pen']=code
        except Exception:
            bpy.data.images.remove(img)
            raise
        return img

def reflect(g,s,p,original,along,center,guide,follow,lateral,select,tracked,facing):
    m=p.math
    mul=lambda a,b:m('MULTIPLY',a,b)
    add=lambda a,b:m('ADD',a,b)
    param=lambda k:tune.val(g,s,k)
    x,y,_=p.split(p.attr('di_stroke_06'))
    # The seam lives behind the head. Slant the ends with the locks and let
    # very little lateral travel cross their partings.
    u=add(add(x,param('pen_shift')),mul(m('SUBTRACT',y,.83),param('pen_slant')))
    u=m('FRACT',add(u,mul(mul(follow,lateral),-.021)))
    q=m('SUBTRACT',along,center)
    if s.hair_axis=='FLOW':q=p.mix(q,guide,.805,'沿头顶弧面落笔')
    denom=m('MAXIMUM',.025,mul(param('hair_width'),4.13))
    def sample(d,label):
        a=m('SUBTRACT',.5,m('DIVIDE',d,denom))
        tex=p.node('ShaderNodeTexImage',label)
        tex.image=brush(s.pen_style)
        tex.extension='EXTEND'
        tex.interpolation='Linear'
        put(g,tex.inputs['Vector'],p.combine(u,a))
        return p.split(tex.outputs['Color'])
    core,points,glow=sample(q,'手绘发束 · 主笔与收尖')
    tail=sample(mul(m('SUBTRACT',q,.172),1.64),'细笔副光带')[0]
    main=add(core,mul(points,param('pen_flecks')))
    fine=add(mul(.185,glow),mul(tail,param('hair_echo')))
    pen=mul(add(main,fine),mul(mul(select,facing),2.86))
    return p.mix(original,pen,mul(param('pen_mix'),tracked),'发片高光 · 手绘比例')
