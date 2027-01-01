# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only checks on images used by the current selection. No repair by name."""
from pathlib import Path
import bpy

def missing(plan):
    seen=set()
    issues=[]
    for it in plan:
        src=it.src
        if not src or not src.node_tree or src in seen:continue
        seen.add(src)
        shader=src.node_tree.nodes.get('mmd_shader')
        alpha=shader.inputs.get('Alpha') if shader else None
        silent=alpha is not None and not alpha.is_linked and alpha.default_value<.001
        # Scan direct texture nodes. Dynamic frame patterns, generated images,
        # linked libraries and packed pixels do not require a single disk file.
        for node in src.node_tree.nodes:
            if node.type!='TEX_IMAGE' or not any(o.is_linked for o in node.outputs):continue
            tex=node.image
            if not tex or tex.source!='FILE' or tex.packed_file or tex.library or not tex.filepath:continue
            if tex in seen:continue
            try:
                path=bpy.path.abspath(tex.filepath)
                if path.startswith(('\\\\','//')) or Path(path).is_file():continue
            except (OSError,ValueError):continue
            seen.add(tex)
            issues.append((src.name,Path(path).name,bool(silent)))
    return issues

def draw(box,issues):
    if not issues:return
    box.separator()
    box.label(text='外部贴图缺失 · %d 张'%len(issues),icon='ERROR')
    for mat,file,silent in issues[:5]:
        box.label(text=mat+' / '+file+('   当前透明' if silent else ''))
    if len(issues)>5:box.label(text='另有 %d 张'% (len(issues)-5))

