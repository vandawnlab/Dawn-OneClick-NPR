# SPDX-License-Identifier: GPL-3.0-or-later
from collections import Counter
import bpy
from bpy.props import EnumProperty, FloatProperty, FloatVectorProperty, BoolProperty, PointerProperty, StringProperty, IntProperty
from mathutils import Vector
from . import profiles, convert, outline, overlays, normals, sunlink

class DAWNINK_PG_settings(bpy.types.PropertyGroup):
    cast_part: EnumProperty(name='同步范围',items=[('FACE','脸影与刘海影','保留各自的角色图'),('HAIR','发束高光','只同步实时输入'),('EYE','虹膜和眼神光','眼部实时输入'),('BROW','透眉','额外眉睫层'),('METAL','金属反光','同步高光功率和分界'),('COLOR','脸部影色','当前脸部材质的暗部乘色'),('ALL','全部实时输入及影色','不替换贴图')])
    batch_folder: StringProperty(name='来源目录',subtype='DIR_PATH')
    batch_target: StringProperty(name='结果目录',subtype='DIR_PATH')
    batch_last: StringProperty(name='最近一次输出',subtype='DIR_PATH')
    batch_kind: EnumProperty(name='文件',items=[('BOTH','PMX + BLEND','PMX 依赖 MMD Tools'),('PMX','PMX','MMD Tools'),('BLEND','BLEND','打开第一场景的可见网格'),('MESHES','GLB / glTF / FBX / OBJ','按文件绑定自动导入'),('EVERY','所有支持的格式','PMX、BLEND、GLB、glTF、FBX 和 OBJ')])
    batch_look: EnumProperty(name='未匹配时',items=[('ORBIT','星轨','二次元'),('BREEZE','晴空','二次元'),('COMIC','美漫','干净人物'),('PIXEL','像素','像素化'),('HYBRID','半写实','物理混合')])
    batch_size: IntProperty(name='预览边长',default=640,min=256,max=2048)
    batch_match: BoolProperty(name='自动匹配角色库',default=True)
    batch_recursive: BoolProperty(name='包含子目录',default=True)
    batch_multi: BoolProperty(name='使用四灯',default=True)
    batch_portrait: BoolProperty(name='优先面部特写',default=True)
    batch_save: BoolProperty(name='另存处理后的 BLEND',default=False,description='保存带预览机位与灯光的副本，纹理仍引用源文件')
    profile_folder: StringProperty(name='角色库目录',subtype='DIR_PATH',description='留空时使用当前 Blender 用户配置下的 DawnInk / Characters')
    profile_name: StringProperty(name='角色名',maxlen=72)
    profile_costume: StringProperty(name='服装 / 版本',maxlen=72)
    library_index: IntProperty(name='档案编号',default=0,min=0)
    # Portrait settings are applied only to generated copies.
    nose_power: FloatProperty(name='鼻侧小块影',min=0,max=1,default=.57,description='使用主脸鼻尖位置，照明偏侧时出现小块暖色阴影。设为零关闭')
    nose_scale: FloatProperty(name='鼻影尺寸',min=.25,max=2,default=.82)
    nose_y: FloatProperty(name='鼻尖纵向微调',min=-.18,max=.18,default=0.,precision=3)
    nose_tint: FloatVectorProperty(name='鼻影色',size=3,subtype='COLOR',min=0,max=1,default=(.81,.49,.43))
    bangs_rig: BoolProperty(name='识别同骨架的独立发片',default=True,
        description='主脸网格没有头发时，从一起处理的同骨架或同父级发片里匹配。多张脸、无共同父级或潜在循环时请手选')
    bangs_auto: BoolProperty(name='仅取额前发片',default=True,description='随头部方向动态筛选额前发片。指定独立发片或顶点组时，优先使用手选范围')
    bangs_precision: EnumProperty(name='投影精度',items=[('ZERO','原网格','不细分接收面'),('ONE','近景','仅在几何节点内简单细分脸部一次'),('TWO','特写','仅在几何节点内简单细分脸部两次，计算量更高')],default='ONE')
    bangs_span: FloatProperty(name='额前范围',min=.42,max=1.36,default=1.02,description='额前发片筛选宽度，按脸宽计算')
    bangs_reach: FloatProperty(name='发片筛选深度',min=.08,max=.65,default=.315,description='从鼻尖向后保留的范围，按脸宽计算')
    auto_eyes: BoolProperty(name='平滑 MMD 眼影透明层',default=True,description='只在生成的目影材质副本上使用透明混合，减少 EEVEE 可见的抖动点')
    iris_rim: FloatProperty(name='虹膜外圈压暗',min=0,max=1,default=.32)
    iris_gradient: FloatProperty(name='瞳孔渐变',min=0,max=1,default=.34)
    eye_glint: FloatProperty(name='独立眼神光',min=0,max=1,default=.30,description='叠加可调小高光，已有贴图高光保留')
    glint_x: FloatProperty(name='眼神光横向',min=-.36,max=.36,default=.19)
    glint_y: FloatProperty(name='眼神光纵向',min=-.32,max=.38,default=.18)
    glint_size: FloatProperty(name='眼神光半径',min=.012,max=.18,default=.047,precision=3)
    glint_tint: FloatVectorProperty(name='眼神光色',size=3,subtype='COLOR',min=0,max=1,default=(.8,.961,1.))
    trace_mode: EnumProperty(name='原画高光',items=[('AUTO','自动','从发片 UV 和局部色阶提取原画亮纹',0),('MASK','遮罩','只转移同一 UV 下灰度图标白的区域',1),('OFF','关闭','保留原贴图，仅使用手绘程序高光',2),('CUT','微调','用黑色保护误选区域。白色保留自动识别的亮纹',3)])
    trace_guide: PointerProperty(type=bpy.types.Image,name='高光引导图',description='黑色保护，白色选中。按发片 UV 采样，建议非彩色')
    trace_bias: FloatProperty(name='筛选偏移',min=-6.,max=12.,default=0.,precision=2,description='减小会收入较淡的亮纹，单位为 8 位明度。更新材质后生效')
    trace_mix: FloatProperty(name='原图追光',min=0.,max=1.,default=1.,description='0 保留底图，1 分离原笔触并按主光反射')
    trace_span: FloatProperty(name='原纹行程',min=0.,max=1.8,default=1.,description='随主光在头部局部坐标下的水平及垂直位移')
    trace_gain: FloatProperty(name='原纹亮度',min=0.,max=2.5,default=1.,description='0 可检查去掉原纹后剩余的发色')
    pen_enable: BoolProperty(name='手绘发束高光',default=True,description='沿变形后头部弧面绘制收尖、缺口和副笔，强度只影响反光')
    pen_style: EnumProperty(name='高光笔形',items=[('ARCH','弧光','带切口的宽笔与短碎光'),('FEATHER','碎羽','错落的分叉细笔'),('RIBBON','绸光','略长的连贯弧光')])
    pen_mix: FloatProperty(name='手绘比例',min=0,max=1.,default=.91)
    pen_shift: FloatProperty(name='笔触横移',min=-.5,max=.5,default=0.,precision=3)
    pen_slant: FloatProperty(name='发束斜向',min=-.7,max=.7,default=.1)
    pen_flecks: FloatProperty(name='细碎亮点',min=0,max=2.,default=.69)
    hair_v2: BoolProperty(name='发束高光 2.0',default=True,description='使用头部弧面流向与发片切线，分离主光带和副光带')
    hair_travel: FloatProperty(name='光带偏移',min=-.32,max=.32,default=0.,precision=3)
    hair_follow: FloatProperty(name='追光幅度',min=0,max=1.6,default=1.)
    hair_echo: FloatProperty(name='第二光带',min=0,max=1,default=.21)
    hair_tip: FloatProperty(name='发梢渐变',min=0,max=1.,default=.26)
    hair_tip_tint: FloatVectorProperty(name='发梢色',size=3,subtype='COLOR',min=0,max=1,default=(.81,.59,1.))
    hair_relief: FloatProperty(name='原画亮斑抑制',min=0,max=1.,default=.58,description='减少浅色发片高亮区的叠白，保持原始发色与贴图文件')
    hair_paint: FloatProperty(name='手绘亮带遮罩',default=.65,min=0,max=1,description='在发束高光上加入有间断的手绘形状。指定灰度图时按发片活动 UV 取样')
    hair_image: PointerProperty(type=bpy.types.Image,name='发丝遮罩图')
    hair_reverse: BoolProperty(name='反转发丝遮罩',default=False)
    bounce: FloatProperty(name='环境染色',min=0,max=1,default=.19,description='按明暗区混入环境色与补光，保护眼睛及线稿')
    bounce_color: FloatVectorProperty(name='环境色',subtype='COLOR',size=3,min=0,max=1,default=(.58,.74,1.))
    warm_key: FloatVectorProperty(name='暖主光',subtype='COLOR',size=3,min=0,max=1,default=(1.,.87,.765))
    cool_fill: FloatVectorProperty(name='冷补光',subtype='COLOR',size=3,min=0,max=1,default=(.67,.76,1.))
    fill_power: FloatProperty(name='冷暖补光',min=0,max=1,default=.23)
    rim_tint: FloatVectorProperty(name='轮廓光色',subtype='COLOR',size=3,min=0,max=1,default=(.61,.82,1.))
    rim_span: FloatProperty(name='轮廓光宽度',min=.03,max=.76,default=.29)
    rim_wrap: FloatProperty(name='逆光方向性',min=0,max=1,default=.84)
    env_print: BoolProperty(name='环境印刷纹理',default=False,description='只对环境分类开放。人物和 MMD 网格不印网点或排线')
    live_tab: EnumProperty(name='调节部位',items=[('FACE','脸部','SDF、刘海投影与鼻影'),
        ('HAIR','头发','阴影平滑与发丝高光'),('EYE','眼睛','虹膜与眼神光'),('BROW','眉睫','前发片遮挡处显示眉睫'),('METAL','金属','金属分区控制')])
    live_panel: BoolProperty(name='实时调节当前角色',default=False)
    eye_panel: BoolProperty(name='眼睛与眼神光',default=False)
    hair_panel: BoolProperty(name='头发与亮带',default=False)
    colors_panel: BoolProperty(name='环境与轮廓光',default=False)
    nose_panel: BoolProperty(name='鼻影形状与位置',default=False)
    # Preserve the original 0, 1 and 3 enum values. A retired slot (2)
    # opens in cel mode; only an explicit Apply can change saved shaders.
    def _medium_get(self):
        value=self.get('medium',0)
        return value if value in {0,1,3,4} else 0
    def _medium_set(self,value):
        self['medium']=value
    medium: EnumProperty(name='画风',get=_medium_get,set=_medium_set,items=[
        ('CEL','二次元','分层上色与独立脸部阴影',0),
        ('COMIC','美漫','干净色块与强轮廓',1),
        ('PIXEL','像素','全图降采样与限色',3),
        ('HYBRID','半写实 NPR','混合真实材质与风格化分色',4)])
    physical: FloatProperty(name='物理材质混合',default=.68,min=0,max=1,description='控制原 BSDF 与风格化分色的混合。脸部、眼睛单独保护')
    face_physical: FloatProperty(name='脸部物理占比上限',default=.145,min=0,max=.52,description='降低时保留干净 SDF 分界和独立刘海投影')
    saturation: FloatProperty(name='色彩饱和度',default=1.085,min=.3,max=1.7)
    mmd_rough: FloatProperty(name='粗糙度偏移',default=0.,min=-.4,max=.4,precision=3)
    mmd_metal: FloatProperty(name='金属度',default=.91,min=0,max=1)
    mmd_scatter: FloatProperty(name='皮肤透光',default=.27,min=0,max=1,description='用于缺少 PBR 参数的 MMD 皮肤和脸部次表面散射')
    mmd_sss_scale: FloatProperty(name='散射距离',default=.0038,min=.00001,max=.08,subtype='DISTANCE',precision=5)
    center_guard: BoolProperty(name='保护眼下、鼻翼与嘴周',default=True,description='半写实模式仅在脸颊外缘混合物理材质，脸部中心只使用独立阴影')
    physical_controls: BoolProperty(name='MMD 材质参数',default=False)
    dot_scale: FloatProperty(name='纹理密度',default=68.,min=5,max=360)
    hatching: BoolProperty(name='环境暗处排线',default=False)
    paper_strength: FloatProperty(name='纹理强度',default=.75,min=0,max=1)
    pixel_mode: BoolProperty(name='像素化与限色',default=False)
    pixel_size: IntProperty(name='像素块大小',default=5,min=1,max=64)
    pixel_lines: FloatProperty(name='像素细线保护',default=.84,min=0.,max=1.,description='量化前补回像素块内被漏采的暗线，保护嘴角与眼线。零为严格中心采样')
    pixel_palette: EnumProperty(name='像素色板',default='HSV',items=[
        ('HSV','保色相','分开量化色相、饱和度与明度，减少天空和皮肤的异色条带'),
        ('RGB','复古 RGB','分别限制红、绿、蓝各通道的级数')])
    pixel_levels: IntProperty(name='每通道色阶',default=5,min=0,max=32)
    cadence: EnumProperty(name='曝光节奏',items=[('1','一拍一','逐帧渲染'),('2','一拍二','每两帧保留一次姿态'),('3','一拍三','每三帧保留一次姿态')],default='1')
    export_controls: BoolProperty(name='抽帧导出',default=False)
    eye_depth: FloatProperty(name='虹膜明暗层次',default=0.,min=0,max=1,description='根据同一网格上的眼睛材质范围压暗上缘，提亮下缘，保留已绘制眼神光')
    foil_zones: BoolProperty(name='分区金属反光',default=True,description='在衣料上识别金线，在饰品中区分暖金、冷银和深铁，可为单槽导入 RGB 分区图')
    foil_power: FloatProperty(name='金属光泽',min=0.,max=2.,default=.92)
    foil_band: FloatProperty(name='亮边位置',min=-.94,max=.9,default=.12)
    foil_spread: FloatProperty(name='高光宽度',min=.15,max=2.,default=.94)
    foil_threshold: FloatProperty(name='暖金筛选',min=.01,max=.92,default=.26)
    zone_map: PointerProperty(type=bpy.types.Image,name='RGB 金属分区图')
    metal_steps: FloatProperty(name='金属反光层次',default=0.,min=0,max=1)
    face_tint: FloatVectorProperty(name='脸部影色',size=3,subtype='COLOR',min=0,max=1,default=(.875,.65,.68))
    hair_tint: FloatVectorProperty(name='发丝高光色',size=3,subtype='COLOR',min=0,max=1,default=(1.,.87,.68))
    hair_break: FloatProperty(name='发束断光',default=0.,min=0,max=1)
    stable_alpha: BoolProperty(name='稳定发片与面部透明边缘',default=True,description='转换近乎不透明的 MMD 发片、五官和衣饰时使用稳定裁切，防止抖动深度触发散点描边。重新应用材质后生效')
    line_support: BoolProperty(name='滤除孤立墨点',default=True,description='在扩展线宽前检查相邻线段，保留主体轮廓、贴图线和透明边缘。更新全图描边后生效')
    strand_cut: FloatProperty(name='发片裁切阈值',default=.60,min=.08,max=.92,description='调高可露出更多发隙，调低保留更多发尖。重新应用材质后生效')
    screen_adapt: BoolProperty(name='随距离细化',default=True,description='按最近可见表面深度，在近景设定宽度与远景单像素线间平滑过渡')
    ink_near: FloatProperty(name='近景距离',min=.01,max=2000.,soft_max=12.,default=3.5,subtype='DISTANCE')
    ink_far: FloatProperty(name='远景距离',min=.02,max=20000.,soft_max=48.,default=11.,subtype='DISTANCE')
    ink_fade: FloatProperty(name='远景保留',min=.05,max=1.,default=.64)
    brow_enable: BoolProperty(name='正面透眉',default=False,description='在同一网格上提取眉睫，沿头部正面投到遮挡它们的发片上，侧视时自动淡出')
    brow_visibility: FloatProperty(name='透眉强度',min=0,max=.88,default=.43)
    eye_visibility: FloatProperty(name='透睫强度',min=0,max=.75,default=.18)
    screen_width: IntProperty(name='线宽（像素）',default=2,min=1,max=12)
    screen_threshold: FloatProperty(name='深度分界',default=.027,min=.0005,max=.5,precision=4)
    screen_opacity: FloatProperty(name='线条浓度',default=.78,min=0,max=1)
    screen_controls: BoolProperty(name='屏幕空间描边',default=False)
    sdf_mode: EnumProperty(name='脸部明暗',items=[
        ('AUTO','内置 SDF','根据头部坐标投射内置带符号距离场，默认面朝局部 −Y'),
        ('MAP','自定义 SDF · 模型 UV','使用活动渲染 UV。灰度图白色区域先亮，建议非彩色数据'),
        ('PROXY','柔和法线','沿用 0.2 版的椭球拟合受光'),
        ('FIT','自动生成角色 SDF','按脸宽、下颌、鼻尖与眼位生成独立距离场，并打包进工程'),
        ('PROJECT','自定义 SDF · 头部正投影','读取导出的角色 SDF 和手工修订图，沿同一头部坐标取样')],default='FIT')
    face_act: BoolProperty(name='表情 SDF · 跟随形态键',default=True,description='分别采样左右表情并修正明暗，保留中性脸手修。缺少表情键时只使用中性脸')
    act_strength: FloatProperty(name='表情跟随',min=0,max=1.6,default=1.,precision=2)
    act_eye: FloatProperty(name='眉眼修正',min=0,max=1.6,default=1.)
    act_lip: FloatProperty(name='嘴角与下颌',min=0,max=1.6,default=1.)
    sdf_dual: BoolProperty(name='SDF 2.0 · 左右独立',default=True,description='分两侧计算脸部深度、遮挡与多角度分界，红通道为画面左侧来光，绿通道为右侧来光')
    sdf_steps: EnumProperty(name='单侧采光角数',items=[('9','9 · 快速','每 22.5°'),('17','17 · 标准','每 11.25°'),('33','33 · 精细','每 5.625°')],default='17')
    sdf_shape: FloatProperty(name='脸型影响',min=0.,max=1.,default=.68,description='脸部曲率、鼻梁、两侧实际遮挡对明暗分界的影响')
    sdf_rg: BoolProperty(name='读取 R / G 双通道',default=False,description='导入双通道图后打开。普通灰度图请关闭')
    brush_channel: EnumProperty(name='修订来光',items=[('R','左光','写入红通道'),('G','右光','写入绿通道'),('BOTH','两侧','同时写入两侧')])
    brush_radius: FloatProperty(name='笔刷半径',min=.003,max=.35,default=.047,precision=3)
    brush_power: FloatProperty(name='提亮 / 压暗',min=-.3,max=.3,default=.035,precision=3)
    brush_erase: BoolProperty(name='擦除修订',default=False,description='恢复自动生成的值，不损伤底图')
    sdf_image: PointerProperty(type=bpy.types.Image,name='脸部 SDF 图')
    sdf_reverse: BoolProperty(name='反转灰度',default=False)
    sdf_mirror: BoolProperty(name='交换受光左右',default=False)
    sdf_offset: FloatProperty(name='分界偏移',min=-.5,max=.5,default=0.,precision=3)
    sdf_soft: FloatProperty(name='SDF 边缘柔度',min=.001,max=.25,default=.026,precision=3)
    sdf_y: FloatProperty(name='轮廓垂直校准',min=-.4,max=.4,default=0.,precision=3)
    sdf_front: EnumProperty(name='头部局部正面',items=[('NY','−Y','MMD 正面'),('PY','+Y','正面向后'),('NX','−X','朝左'),('PX','+X','朝右')])
    bangs: BoolProperty(name='刘海独立投影',default=True)
    bangs_object: PointerProperty(type=bpy.types.Object,name='独立发片',poll=lambda s,o:o.type=='MESH',
        description='留空时先取本体的头发槽，再找一起选中的同骨架发片。请勿指定接收投影的脸本身')
    bangs_group: StringProperty(name='投影顶点组',description='留空时按发片或材质槽投影。填写时仅用投影源中这个顶点组')
    bangs_range: FloatProperty(name='投影距离',min=.01,max=1.,default=.215,precision=3)
    bangs_lift: FloatProperty(name='向额前偏移',min=0,max=1.,default=.16)
    bangs_feather: FloatProperty(name='投影羽化',min=0,max=.25,default=.045,precision=3)
    bangs_strength: FloatProperty(name='刘海影浓度',min=0,max=1.,default=.76)
    bangs_height: FloatProperty(name='下缘高度',min=0,max=1.,default=.42)
    bangs_tint: FloatVectorProperty(name='刘海影色',size=3,subtype='COLOR',min=0,max=1,default=(.87,.58,.63))
    bangs_controls: BoolProperty(name='投影范围与来源',default=False)
    hair_aniso: FloatProperty(name='各向异性',min=0,max=1.,default=.8)
    hair_axis: EnumProperty(name='发束方向',items=[('FLOW','头顶向下','沿头部上轴在发片上的投影'),('U','UV 横向','沿活动 UV 的 U 切线'),('V','UV 纵向','沿活动 UV 的 V 副切线')])
    stability: FloatProperty(name='动画抗闪烁',min=0,max=1,default=.56,
        description='提高分色与高光的最小过渡宽度，平滑 SDF 左右交替，降低刘海投影跳变。无需前帧缓存')
    auto_sun: BoolProperty(name='自动跟随唯一太阳灯',default=True,
        description='套用时在当前视图层中寻找唯一可渲染、未禁用的太阳灯。多个太阳请手动指定，关闭后可设固定方向')
    quick_apply: BoolProperty(name='点击预设直接套用',default=False,
        description='开启后选择风格即执行材质更新和全图合成，范围与套用画风按钮相同')
    trial_key: PointerProperty(type=bpy.types.Object,options={'HIDDEN','SKIP_SAVE'})
    trial_mode: StringProperty(options={'HIDDEN','SKIP_SAVE'})
    trial_rotation: FloatVectorProperty(size=4,options={'HIDDEN','SKIP_SAVE'})
    sun_controls: BoolProperty(name='直接旋转主光',default=False)
    light_fill: PointerProperty(type=bpy.types.Object,name='补光',poll=lambda s,o:sunlink.is_light(o))
    light_rim: PointerProperty(type=bpy.types.Object,name='轮廓光',poll=lambda s,o:sunlink.is_light(o))
    light_local: PointerProperty(type=bpy.types.Object,name='局部光',poll=lambda s,o:sunlink.is_light(o))
    sun_target: PointerProperty(type=bpy.types.Object,name='跟随主光',
        poll=lambda s,o:sunlink.is_light(o),
        description='手选灯光后套用一次。太阳灯取旋转，点光、面光和聚光灯取位置。留空时仅自动识别太阳灯')
    auto_parts: BoolProperty(name='自动包含关联部件',default=True,
        description='所选网格会带上同骨架或同一空物体下的可见部件。可关闭以只处理明确选中的网格。小人只接受一个角色')
    smart_slots: BoolProperty(name='推断未知材质',default=True,
        description='对未分类材质，检查着色器、颜色与贴图通道，并参考网格、骨架和材质所在区域。无充分证据则使用通用分类')
    follow_dance: BoolProperty(name='立体像素自动绑定',default=True,
        description='识别人形骨架后建立独立关节和实时约束，跟随躯干、头部、四肢及识别出的表情。关闭时保留静态分件')
    full_health: BoolProperty(name='展开体检',default=False,options={'SKIP_SAVE'})
    motion_shadows: BoolProperty(name='动态阴影稳定',default=True,
        description='使用多点头部跟踪、稳定投影范围和渐变遮挡，减少转头或变表情时的跳影。重新套用后生效')
    figure_mode: EnumProperty(name='形体',items=[('AUTO','自动判断','识别人形角色。动物、机甲、道具保留原比例'),
        ('HUMAN','人形','按头、躯干、四肢生成小人'),('SHAPE','原形','保留模型原比例，按三种像素精度重建')],default='AUTO')
    scope: EnumProperty(name="范围",items=[
        ('ALL','所选网格','转换或还原选择中所有可用材质槽'),
        ('SLOT','活动槽','仅转换或还原活动物体的当前材质槽'),
        ('VISIBLE','全可见','处理当前视图中所有可编辑的可见网格，包含未选中物体')])
    category: EnumProperty(name='分类',items=profiles.CATEGORIES,default='AUTO')
    slot_type: EnumProperty(name='当前槽分类',items=profiles.CATEGORIES,default='AUTO')
    use_template: BoolProperty(name='使用内置样本替换外观',default=False,
        description='仅对指定分类的活动槽生效。临时改用内置底色与纹理，保留原材质供还原。取消勾选后更新可改回原图分色')
    bands: EnumProperty(name='色阶',items=[('2','二阶','大色块'),('3','三阶','增加过渡色')],default='3')
    palette: EnumProperty(name='暗部色调',items=[
        ('NATURAL','自然','保留各分类预设的暗部色'),
        ('COOL','蓝调','偏蓝紫的冷阴影'),('WARM','暮色','偏红的暖阴影')])
    lighting: EnumProperty(name='明暗来源',items=[
        ('KEY','主光方向','按主光方向或固定方向分色。点光、面光和聚光灯按中心位置计算，分色不模拟衰减与灯锥。支持 EEVEE 与 Cycles',0),
        ('MULTI','多光源','独立追踪主光、补光、轮廓光与局部光的方向、能量和颜色',2),
        ('SCENE','场景灯光','仅限 EEVEE，白色漫反射的明度决定色阶，需场景灯光',1)])
    direction: FloatVectorProperty(name='光源方向',size=3,subtype='DIRECTION',
        default=tuple(Vector((-.62,-.56,.70)).normalized()),
        description='世界空间，指向光源。场景灯光模式下用于独立脸部受光和人工高光')
    gain: FloatProperty(name='灯光增益',default=1.,min=.01,max=20,soft_max=4)
    threshold: FloatProperty(name='分界位置',default=.28,min=-.65,max=1.4,soft_min=0,soft_max=1,
                             description='增大时暗部面积扩大，各分类会叠加偏移')
    softness: FloatProperty(name='边界柔度',default=.046,min=0,max=.4,precision=3)
    shadow: FloatProperty(name='暗部深度',default=1.,min=0,max=1.7)
    ink: FloatProperty(name='内描线',default=.133,min=0,max=.42,precision=3,
        description='基于掠射角的暗边，适合平滑曲面。硬表面预设禁用，非等宽外轮廓')
    ink_color: FloatVectorProperty(name='线色',subtype='COLOR',size=3,default=(.018,.013,.045),min=0,max=1)
    shell: BoolProperty(name='附加外描边',default=False,
        description='仅所选网格模式。未勾选时不新增或更新外壳，移除请用下方按钮。适合闭合模型')
    shell_width: FloatProperty(name='局部线宽',default=.003,min=.00001,soft_max=.05,
        subtype='DISTANCE',precision=5,description='物体局部坐标的外扩距离，未应用缩放会影响可见线宽')
    rim: FloatProperty(name='边缘光',default=.46,min=0,max=2.)
    spec: FloatProperty(name='块面高光',default=.62,min=0,max=2.)
    fog: FloatProperty(name='远景雾量',default=0.,min=0,max=1,
        description='只对建筑、地表、植被、水面、云生效。取决于当前观察深度')
    near: FloatProperty(name='雾起点',default=15,min=0,subtype='DISTANCE')
    far: FloatProperty(name='雾终点',default=80,min=.01,subtype='DISTANCE')
    fog_color: FloatVectorProperty(name='雾色',subtype='COLOR',size=3,default=(.51,.74,.98),min=0,max=1)
    advanced: BoolProperty(name='光照与线条',default=False)
    mmd_face: BoolProperty(name='脸部独立受光',default=True,
        description='沿变形后的脸部范围拟合柔和受光法线。脸部始终使用指定的光源方向，避开碎投影')
    face_depth: FloatProperty(name='脸部阴影深度',min=0,max=1.6,default=.86,
        description='降低可淡化侧脸阴影，设为零可用纯平涂')
    face_edge: FloatProperty(name='侧脸分界',min=-.8,max=1.,default=-.106)
    face_softness: FloatProperty(name='侧脸柔度',min=.01,max=.8,default=.18)
    smoothing: FloatProperty(name='发丝与衣褶平滑',min=0,max=1.,default=.48,
        description='把相邻顶点的受光方向平滑混合，保留模型原始法线和轮廓')
    smooth_single: BoolProperty(name='也平滑独立衣料和皮肤网格',default=False)
    glass_mix: FloatProperty(name='玻璃分色占比',min=0,max=1.,default=.18,
        description='0 保持原有物理折射，增大将混入更多分色外观')
    hair_ink: FloatProperty(name='发片内描线',min=0.,max=1.,default=0.,precision=2,
        description='仅调节发片掠射面上的材质墨线。浅色头发可保持为 0，用全图描边保留外轮廓')
    hair_form: FloatProperty(name='发顶阴影平滑',default=.74,min=0.,max=1.,
        description='按头部体积柔化发片明暗交界，减少刘海阴影直角和碎块。零保留原发片受光，不更改高光或模型法线')
    hair_sheen: FloatProperty(name='发丝光带亮度',min=0,max=3.,default=1.85)
    hair_line: FloatProperty(name='光带高度',min=-.5,max=1.,default=.36)
    hair_width: FloatProperty(name='光带宽度',min=.005,max=.45,default=.14)
    map_relief: FloatProperty(name='减弱 MMD 重复光照',min=0,max=1.,default=.37,
        description='衰减静态 Toon 与部分 Sphere 贴图强度，避免与新明暗重复。固定参数不动动画连接')
    portrait_controls: BoolProperty(name='人物与阴影',default=False)
    mmd_layers: BoolProperty(name='分离 MMD 重合表情与衣层',default=True,
        description='在求值时分离精确重合的表情与衣层，并识别成对的内外衬与反向复制层。取消勾选后使用整物体更新可关闭')

class _Selection:
    @classmethod
    def poll(cls,context):
        if not context.scene or context.mode!='OBJECT':
            return False
        if context.scene.dawn_ink.scope=='SLOT':
            o=context.active_object
            return bool(convert.eligible(o) and o.select_get())
        key='visible_objects' if context.scene.dawn_ink.scope=='VISIBLE' else 'selected_objects'
        return any(convert.eligible(ob) or (key=='selected_objects' and context.scene.dawn_ink.auto_parts and ob.type in {'ARMATURE','EMPTY'}) for ob in getattr(context,key,()))

def execute_change(op,context,restore=False):
    from .workflow import drain
    return drain(change_steps(op,context,restore))

def change_steps(op,context,restore=False):
    s=context.scene.dawn_ink
    if not restore:
        engine=context.scene.render.engine
        if engine not in {'CYCLES','BLENDER_EEVEE'} or (s.lighting=='SCENE' and engine!='BLENDER_EEVEE'):
            op.report({'WARNING'},'固定方向支持 EEVEE / Cycles，场景灯光模式需要 EEVEE')
            return {'CANCELLED'}
        if s.fog and s.far<=s.near:
            op.report({'WARNING'},'雾终点应大于起点')
            return {'CANCELLED'}
        if s.lighting=='MULTI':
            from . import studio
            issue=studio.validate(s)
            if issue:
                op.report({'WARNING'},issue)
                return {'CANCELLED'}
        if not sunlink.resolve(s) and Vector(s.direction).length<.001:
            op.report({'WARNING'},'请选择有效的光源方向')
            return {'CANCELLED'}
    plan,skips,_=convert.collect(context,restore)
    if not plan:
        op.report({'WARNING'},('没有可还原的材质槽' if restore else '没有适用的材质槽')+'  '+convert.brief(skips))
        return {'CANCELLED'}
    if not restore and not context.scene.get('_di_board_token') and s.scope!='SLOT':
        from . import checkup
        report,_=checkup.inspect(context,[i.obj for i in plan],plan=plan,required=False)
        if report.counts['ERROR']:
            op.report({'WARNING'},'模型体检未通过，请查看面板')
            return {'CANCELLED'}
    if not restore and s.mmd_face and any(i.role=='FACE' for i in plan):
        if s.sdf_mode in {'MAP','PROJECT'} and not s.sdf_image:
            op.report({'WARNING'},'请选择脸部 SDF 图像，或改用自动生成')
            return {'CANCELLED'}
        if s.bangs and s.bangs_group.strip():
            sources={s.bangs_object or it.obj for it in plan if it.role=='FACE'}
            if any(not o.vertex_groups.get(s.bangs_group.strip()) for o in sources):
                op.report({'WARNING'},'投影顶点组不存在。请清空该栏或重新选择')
                return {'CANCELLED'}
        if s.bangs and s.bangs_object and any(i.obj==s.bangs_object and i.role=='FACE' for i in plan):
            op.report({'WARNING'},'独立发片不能指向接收阴影的网格。同网格请留空')
            return {'CANCELLED'}
    shells=[]
    layers=[]
    edits=[]
    try:
        if not restore and s.scope!='SLOT' and s.shell:
            shells=outline.apply(outline.targets(plan),s)
        if not restore and s.scope!='SLOT' and s.mmd_layers:
            layers=overlays.add(plan)
        from . import facefit
        yield .07,'拟合角色距离场与表情'
        fitted={} if restore else facefit.prepare(plan,s)
        yield .30,'构建法线与独立投影'
        edits,obsolete=normals.synchronize(plan,s,restore,fitted)
        yield .49,'分析发色贴图与笔触'
        count=yield from convert.change_steps(plan,s,restore,fitted)
    except Exception as ex:
        outline.rollback(edits)
        outline.rollback(layers)
        outline.rollback(shells)
        import traceback
        traceback.print_exc()
        op.report({'ERROR'},'材质处理未完成：'+str(ex))
        return {'CANCELLED'}
    for ob,mod in obsolete:
        ob.modifiers.remove(mod)
    msg = ('已还原' if restore else '已处理')+f'  {count} 个网格 / {len(plan)} 个材质槽'
    if not restore:
        kept=sum(item.obj.material_slots[item.idx].material.get('_di_mode','').endswith('直通') for item in plan)
        if s.sdf_mode=='FIT' and s.mmd_face:
            targets={it.obj for it in plan if it.role=='FACE'}
            if targets:msg+='   专属 SDF %d'%len(fitted)
            if targets-set(fitted):msg+='   内置回退 %d'%len(targets-set(fitted))
        if kept:
            msg+=f'  含直通 {kept}'
    touched={i.obj for i in plan}
    if restore:
        clean={ob for ob in touched if not any(convert.managed(sl.material) for sl in ob.material_slots)}
        overlays.clear(clean)
    elif s.scope!='SLOT' and not s.mmd_layers:
        overlays.clear(touched)
    elif s.scope!='SLOT':
        # A renamed or removed lining must not leave a stale slot offset.
        overlays.clear(touched-{rec[0] for rec in layers})
        if layers:msg+='   MMD 重合层分离 %d'%len(layers)
    if restore:
        removed=outline.remove(clean)
        if removed:
            msg+='   移除外描边 %d'%removed
    elif s.shell and s.scope!='SLOT':
        msg+='   外描边 %d'%len(shells)
    if not restore:
        sun=sunlink.resolve(s)
        if sun:msg+='   跟随 '+sun.name
        elif s.auto_sun and len(sunlink.candidates(s))>1:msg+='   多盏太阳 · 请指定主光'
    if skips:
        msg += '   跳过 '+convert.brief(skips)
    op.report({'INFO'},msg)
    return {'FINISHED'}

class DAWNINK_OT_apply(_Selection,bpy.types.Operator):
    """从原材质生成新副本，保留底色连线。更新会替换上次生成的版本"""
    bl_idname='dawn_ink.apply'
    bl_label='一键三渲二 / 更新'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        return execute_change(self,context)

class DAWNINK_OT_restore(_Selection,bpy.types.Operator):
    """还原指定范围的原始槽链接，已手动更换的材质会跳过"""
    bl_idname='dawn_ink.restore'
    bl_label='还原原材质'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        return execute_change(self,context,True)

def active_sdf(context):
    obj=context.active_object
    if not obj or obj.type!='MESH':return None
    mod=normals.modifier(obj)
    if not mod:return None
    img=mod.node_group.get('_di_sdf_image')
    if not isinstance(img,bpy.types.Image):return None
    return img

class DAWNINK_OT_export_sdf(bpy.types.Operator):
    """另存头部正投影映射。SDF 2.0 使用 R 和 G 两个通道，旧版为灰度"""
    bl_idname='dawn_ink.export_sdf'
    bl_label='另存角色 SDF 图'
    filepath: StringProperty(name='PNG 文件',subtype='FILE_PATH')
    filter_glob: StringProperty(default='*.png',options={'HIDDEN'})
    check_existing: BoolProperty(default=True,options={'HIDDEN'})
    @classmethod
    def poll(cls,context):
        return bool(active_sdf(context))
    def invoke(self,context,event):
        image=active_sdf(context)
        self.filepath=bpy.path.clean_name(context.active_object.name)+'-SDF-'+image.get('_di_fit','')[:5]+'.png'
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}
    def check(self,context):
        path=bpy.path.ensure_ext(self.filepath,'.png')
        changed=path!=self.filepath
        self.filepath=path
        return changed
    def execute(self,context):
        if not self.filepath.strip():
            self.report({'WARNING'},'请选择 PNG 路径')
            return {'CANCELLED'}
        img=active_sdf(context)
        if not img or not img.packed_file:
            self.report({'WARNING'},'请先重新套用自动生成的角色 SDF')
            return {'CANCELLED'}
        try:
            dst=bpy.path.ensure_ext(bpy.path.abspath(self.filepath),'.png')
            data=bytes(img.packed_file.data)
            if not data.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ValueError('贴图格式不符，请重新生成')
            with open(dst,'wb') as out:out.write(data)
        except (ValueError,OSError) as exc:
            self.report({'WARNING'},'导出失败 · '+str(exc))
            return {'CANCELLED'}
        self.report({'INFO'},'已另存头部正投影 SDF 图')
        return {'FINISHED'}

class DAWNINK_OT_import_sdf(bpy.types.Operator):
    """将修过的正投影距离场作为新数据导入并打包。原图片和模型 UV 保持不变"""
    bl_idname='dawn_ink.import_sdf'
    bl_label='导入修订的正投影 SDF'
    bl_options={'REGISTER','UNDO'}
    filepath:StringProperty(name='正投影 SDF',subtype='FILE_PATH')
    filter_glob:StringProperty(default='*.png;*.tif;*.tiff;*.exr',options={'HIDDEN'})
    def invoke(self,context,event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}
    def execute(self,context):
        from pathlib import Path
        path=Path(bpy.path.abspath(self.filepath))
        if not path.is_file() or path.suffix.lower() not in {'.png','.tif','.tiff','.exr'}:
            self.report({'WARNING'},'请选择一张 PNG、TIFF 或 EXR 距离场')
            return {'CANCELLED'}
        image=None
        try:
            image=bpy.data.images.load(str(path),check_existing=False)
            if min(image.size)<2:
                raise ValueError('图片为空')
            image.colorspace_settings.name='Non-Color'
            image.pack()
            if not image.packed_file:raise ValueError('无法打包')
        except Exception as exc:
            if image and not image.users:bpy.data.images.remove(image)
            self.report({'WARNING'},'未能读取正投影 SDF · '+str(exc))
            return {'CANCELLED'}
        s=context.scene.dawn_ink
        s.sdf_image=image
        import numpy as np
        # Atlas export uses distinct red and green channels. Grayscale stays legacy.
        delta=[abs(image.pixels[k]-image.pixels[k+1]) for k in
               (4*(image.size[1]//2*image.size[0]+int(image.size[0]*u)) for u in (.18,.32,.68,.82))]
        s.sdf_rg=bool(np.mean(delta)>.12)
        s.sdf_mode='PROJECT'
        s.sdf_reverse=False
        self.report({'INFO'},'已载入正投影'+('双通道图' if s.sdf_rg else '灰度图')+'，选择对应角色后点击套用')
        return {'FINISHED'}

class DAWNINK_OT_scan(_Selection,bpy.types.Operator):
    """只读检查选区内的分类与跳过原因"""
    bl_idname='dawn_ink.scan'
    bl_label='检查选区'
    def execute(self,context):
        items,skips,errors=convert.collect(context)
        from . import assets
        missing=assets.missing(items)
        counts=Counter(i.role for i in items)
        modes=Counter('内置样本' if i.sample or not i.src else convert.mode(i.src) for i in items)
        def draw(menu,ctx):
            col=menu.layout.column(align=True)
            col.label(text=f'{len(set(i.obj for i in items))} 网格  /  {len(items)} 槽  /  跳过 {sum(skips.values())} 项')
            for mode,count in modes.most_common():
                col.label(text=f'{mode}   {count}')
            col.separator()
            for role,count in counts.most_common():
                col.label(text=f'{profiles.LOOKS[role].label}     {count}')
            evidence=Counter(i.reason for i in items if i.reason not in {'原材质标签','材质分类','固定分类'})
            for label,count in evidence.most_common(6):
                col.label(text=f'{label} · {count} 槽',icon='INFO')
            assets.draw(col,missing)
            if skips:
                col.separator()
                for why,n in skips.items():
                    col.label(text=f'{why}    {n}',icon='INFO')
                for item in errors:
                    col.label(text=item)
        if not bpy.app.background:
            context.window_manager.popup_menu(draw,title='Dawn的一键三渲二 · 材质检查',icon='VIEWZOOM')
        else:
            print('Dawn Ink',counts,modes,skips,errors,'Missing images',missing)
        return {'FINISHED'}

class DAWNINK_OT_sun(bpy.types.Operator):
    """读取活动太阳或场景中首个可渲染太阳灯的当前朝向，不会绑定或移动灯光"""
    bl_idname='dawn_ink.sun'
    bl_label='复制当前方向并固定'
    bl_options={'REGISTER','UNDO'}
    def execute(self,context):
        sun=next((o for o in [context.active_object,*context.scene.objects]
                  if o and o.type=='LIGHT' and o.data.type=='SUN' and not o.hide_render),None)
        if sun is None:
            self.report({'WARNING'},'场景里没有可用的太阳灯')
            return {'CANCELLED'}
        context.scene.dawn_ink.auto_sun=False
        context.scene.dawn_ink.sun_target=None
        context.scene.dawn_ink.direction = sun.matrix_world.to_quaternion() @ Vector((0,0,1))
        self.report({'INFO'},'已读取 '+sun.name+'，请点更新')
        return {'FINISHED'}

class DAWNINK_OT_view(bpy.types.Operator):
    """将当前 3D 视图切换为渲染预览，返回实体模式可用 Z 菜单"""
    bl_idname='dawn_ink.view'
    bl_label='渲染预览'
    @classmethod
    def poll(cls,context):
        return getattr(context.space_data,'type',None)=='VIEW_3D'
    def execute(self,context):
        context.space_data.shading.type='RENDERED'
        return {'FINISHED'}

classes=(DAWNINK_PG_settings,DAWNINK_OT_apply,DAWNINK_OT_restore,DAWNINK_OT_export_sdf,DAWNINK_OT_import_sdf,DAWNINK_OT_scan,DAWNINK_OT_sun,sunlink.DAWNINK_OT_add_sun,sunlink.DAWNINK_OT_key_test,DAWNINK_OT_view,outline.DAWNINK_OT_clear_shell)
