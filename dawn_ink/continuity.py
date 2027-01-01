# SPDX-License-Identifier: GPL-3.0-or-later
"""Connected support for the depth branch of the line renderer."""
import bpy

def connected(g,mask,fraction,start=-1470,top=-555):
    # All tests operate on the depth-edge mask before expansion. The picture,
    # texture alpha, silhouette and original MMD line art pass through unchanged.
    def insert(t,x,y,label):
        a=g.nodes.new(t)
        a.location=(start+x,top+y)
        a.label=label
        return a
    def link(v,s):
        if isinstance(v,bpy.types.NodeSocket):g.links.new(v,s)
        else:s.default_value=v
    def calc(op,x,y,a,b,name):
        n=insert('ShaderNodeMath',x,y,name)
        n.operation=op
        link(a,n.inputs[0]);link(b,n.inputs[1])
        return n.outputs[0]
    def count(size,y,signal=mask):
        # Box filter of a scalar mask has an exact pixel count. The output
        # remains a coverage estimate for fractional depth changes.
        n=insert('CompositorNodeBlur',0,y,'线段邻域 · %d px'%(size*2+1))
        n.inputs['Type'].default_value='Flat'
        n.inputs['Size'].default_value=(size,size)
        n.inputs['Separable'].default_value=True
        link(signal,n.inputs[0])
        return calc('MULTIPLY',230,y,n.outputs[0],(size*2+1)**2,'邻域覆盖量')
    # Count coverage in a two-pixel-wide ring. A continuing line crosses
    # the ring, while an isolated pinhole does not. The second test checks
    # for an immediate neighbor so two nearby specks cannot support each other.
    far,inner,lo,hi=5,3,1.22,2.86
    original=mask
    reach=calc('SUBTRACT',440,0,count(far,0),count(inner,-320),'延续性')
    close=count(1,-640)
    near=insert('ShaderNodeMapRange',411,-595,'邻接')
    near.interpolation_type='SMOOTHSTEP';near.clamp=True
    link(close,near.inputs[0])
    near.inputs[1].default_value=1.17
    near.inputs[2].default_value=1.98
    mask=calc('MULTIPLY',632,-349,mask,near.outputs[0],'相邻线')
    bound=insert('ShaderNodeMapRange',655,0,'线段连续性')
    bound.interpolation_type='SMOOTHSTEP';bound.clamp=True
    link(reach,bound.inputs[0])
    bound.inputs[1].default_value=lo
    bound.inputs[2].default_value=hi
    supported=calc('MULTIPLY',885,0,mask,bound.outputs[0],'抑制孤立墨点')
    # Reject sparse, broken depth seeds after the first connectivity pass.
    # Test only internal strokes. Silhouettes are restored separately below.
    density=count(3,-946,supported)
    coherent=insert('ShaderNodeMapRange',555,-927,'局部连续笔画')
    coherent.interpolation_type='SMOOTHSTEP';coherent.clamp=True
    link(density,coherent.inputs[0])
    coherent.inputs[1].default_value=2.35
    coherent.inputs[2].default_value=4.75
    supported=calc('MULTIPLY',1087,35,supported,coherent.outputs[0],'抑制断续细点')
    # Full silhouettes keep their exact depth mask, even a lone thin tip.
    solid=calc('GREATER_THAN',880,-338,fraction,.55,'独立前景轮廓')
    keep=calc('MULTIPLY',1090,-296,solid,original,'保留细小轮廓')
    return calc('MAXIMUM',1310,0,supported,keep,'连续深度线')
