# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-slot style library. No file access or scene writes during classification."""
import re
import unicodedata
from functools import lru_cache
from typing import NamedTuple

class Look(NamedTuple):
    label: str
    tint: tuple      # shadow RGB multiplier in scene-linear space
    bias: float      # band threshold offset
    bright: float
    rim: float
    spec: float
    ink: float
    words: str


# Blender persists an enum's numeric ID. Keep v0.1's first 13 IDs unchanged.
LOOKS = {
    'SKIN': Look('人物 · 身体皮肤', (.87,.63,.63), -.15, 1.035, .021, 0, .34,
        'skin head body neck ear ears hand hands leg legs arm arms torso feet foot fingernail nail nails toenail shoulder limb limbs hips 肤 皮肤 皮膚 肌 肌肤 肌膚 肌上 肌下 身体 身體 头部 耳朵 耳 体 體 体上 体下 軀 手 腿 足 脚 腳 手臂 手背 脚背 腳背 指甲 胸部 腹部 脖子 首 头皮'),
    'HAIR': Look('人物 · 头发', (.62,.54,.76), -.025, 1.035, .057, .071, .56,
        'hair bangs ponytail fringe lock locks braid braids hairback hairfront headhair hairbase 髮 髪 发 髮絲 髪絲 頭髮 头发 发丝 刘海 劉海 发辫 发束 前发 后发 发尾 发梢 后脑勺 後腦勺 头毛'),
    'EYE': Look('人物 · 虹膜与瞳孔', (.94,.95,1), -.39, 1.02, 0, .012, 0,
        'eye eyes iris pupil pupils eyeiris eyeball 目 眼 眼球 眼睛 眼珠 左眼 右眼 瞳 虹膜 黑目 黒目 龙目 龍目'),
    'CLOTH': Look('人物 · 服装与布料', (.55,.56,.73), -.025, 1.07, .039, .009, .68,
        'cloth clothes clothing top tops onepiece dress hat coat glove gloves shirt shoe shoes sandals boots boot fabric belt scarf sock socks jacket uniform skirt beret sleeve sleeves mantle flag cape pants trousers hood hoodie bag collar attire 衣 服 布 裤 裙 帽 鞋 袖 袜 旗 靴 巾 裙子 裤子 衣服 服装 鞋子 外套 腰带 腰帶 背带 背帶 腰布 臂带 肩帶 肩带 腿带 領巾 领巾 围巾 袖口 领口 领子 手套 袖子 前結 挂带 披风 披肩 肩披 领带 围脖 眼罩 水着 内着 內著 內著肌 腿套 下摆 后摆 短裤 上衣 外衣 衣物 旗面 帽子 外裙 内裙 裙帶 腿边 褶皱 面料'),
    'METAL': Look('通用 · 金属与铠甲', (.35,.38,.52), .055, 1.14, .115, .47, .86,
        'metal metallic brass gold silver steel iron armor armour buckle bronze alloy chrome aluminium aluminum copper titanium 金属 金屬 银 銀 钢 鋼 铜 銅 铠甲 盔甲 机甲 機甲 機體 铁 鐵 徽章 手链 手鏈 金飾 金饰 鏤空鏈 手甲 链条 鎖鏈 指环'),
    'INK': Look('人物 · 五官线与平涂', (1,1,1), 0, 1, 0, 0, 0,
        'ink liner lash lashes brow brows eyebrow eyebrows eyelash eyelashes eyeline eyeliner outline lineart eyelid eyeshade eyeline eyelids eyeliner linework 睫 眉 眉睫 睫眉 眉毛 まつ毛 眼睫 睫毛 线稿 眼线 眼線 口线 嘴线 目影 二重 眼影 眼角线 エッジ 描边 描邊'),
    'BUILDING': Look('环境 · 建筑与硬表面', (.50,.56,.77), .02, 1.055, 0, 0, 0,
        'building wall house architecture arch tile roof door brick fence tower window frame platform floor room gate concrete city cottage lighthouse facade ceiling stairs sidewalk 建筑 房 屋 楼 墙 瓦 窗 门 灯塔 楼房 房屋 城墙 围栏 地板 水泥 城市 混凝土 砖瓦 屋顶 门框 窗框 台阶 窗户 大楼'),
    'LAND': Look('环境 · 地表与土壤', (.54,.61,.77), -.01, 1.035, 0, 0, 0,
        'ground land terrain hill mountain sand road beach island soil trail dirt field meadow 地面 地表 山 道路 沙滩 土壤 海岛 泥土 地形 山坡 沙地 陆地 泥地 沙土'),
    'FOLIAGE': Look('环境 · 树冠与灌木', (.40,.59,.59), -.115, 1.12, .018, 0, .11,
        'foliage leaf leaves tree bush plant canopy hedge vegetation shrub forest branches 植被 树 叶 灌木 树冠 树叶 树丛 树林 绿植 植物 树木 葉っぱ'),
    'WATER': Look('环境 · 水面', (.61,.80,.95), -.12, 1.025, .085, .21, 0,
        'water sea lake ocean river wave waves pond foam lagoon surf 水 海面 海水 水面 湖泊 河水 溪流 河流 波浪 浪花 水花 湖水 水波'),
    'SKY': Look('环境 · 天空与远景平涂', (1,1,1), 0, 1, 0, 0, 0,
        'sky backdrop skybox skydome skysphere horizon 天空 天幕 远景 背景 天穹 天际线 天空盒'),
    'CLOUD': Look('环境 · 云', (.70,.82,1), -.2, 1.06, .015, 0, 0,
        'cloud clouds cumulus 云 雲 云层 雲層 白云 云朵 积云'),
    'GENERAL': Look('通用 · 未分类物体', (.53,.56,.73), -.01, 1.065, .038, .026, .65, ''),
    'FACE': Look('人物 · 脸部', (.96,.744,.738), -.26, 1.01, 0, 0, 0,
        'face facial facebase cheek nose 脸 臉 颜 顏 顔 面 脸部 面部 脸颊 脸皮 顔面 颜面'),
    'SCLERA': Look('人物 · 眼白', (.95,.969,1), -.44, 1, 0, 0, 0,
        'sclera eyewhite whites 白目 目白 眼白 白眼'),
    'MOUTH': Look('人物 · 唇与口腔', (.896,.686,.68), -.23, 1, 0, 0, 0,
        'mouth lip lips tongue tonuge oral gum gums 口 舌 嘴 口腔 口舌 舌头 口内 口中 口紅 唇 嘴唇'),
    'TEETH': Look('人物 · 牙齿', (.81,.83,.92), -.29, 1, 0, 0, 0,
        'teeth tooth fang fangs 牙 歯 齿 齒 牙齿 牙齒 虎牙'),
    'EXPRESSION': Look('人物 · 表情与眼神光', (1,1,1), 0, 1, 0, 0, 0,
        'expression blush eyeglint eyehighlight highlight sparkle exp biaoq bq 表情 颜赤 顏赤 照れ 頬染め 頬 星目 目星 目光 瞳光 瞳高光 眼神光 脸红 腮红 面纹 はぅ はちゅ目 なごみ'),
    'LEATHER': Look('人物 · 皮革', (.43,.389,.478), .035, 1.065, .049, .079, .69,
        'leather hide suede 皮革 真皮 皮质 皮鞋 皮带 皮衣 皮靴 皮包 皮套 皮夾'),
    'SILK': Look('人物 · 丝绸与缎带', (.61,.55,.81), -.04, 1.105, .076, .136, .47,
        'silk satin ribbon ribbons bowtie legbow velvet 丝绸 絲綢 缎带 丝带 飘带 蝴蝶结 发带 绸带 丝巾 领结 綢緞 结绳 後腰結 后結'),
    'FUR': Look('人物 · 绒毛与兽耳', (.65,.621,.745), -.126, 1.057, .073, .008, .22,
        'fur fluff fluffy fuzzy plush wool fleece catsear catsears tail 绒毛 毛绒 绒布 皮草 毛发 毛皮 兽耳 猫耳 兔耳 狐耳 狼耳 尾 尾巴'),
    'LACE': Look('人物 · 蕾丝与薄纱', (.74,.72,.84), -.094, 1.028, .036, .012, .12,
        'lace tulle chiffon veil gauze 蕾丝 蕾絲 花边 纱裙 薄纱 头纱 網紗 纱布 裙星網'),
    'STOCKING': Look('人物 · 丝袜与长袜', (.70,.625,.752), -.072, 1.042, .043, .038, .27,
        'stockings stocking hosiery tights pantyhose leggings 丝袜 長襪 长袜 腿袜 黑丝 白丝 连裤袜'),
    'FEATHER': Look('人物 · 羽毛与翅膀', (.60,.677,.843), -.127, 1.074, .069, .035, .37,
        'feather feathers wing wings plume 羽 翼 羽毛 翅膀 羽翼 耳羽 翼羽'),
    'ACCESSORY': Look('人物 · 饰品与配件', (.48,.48,.68), .008, 1.083, .064, .094, .70,
        'accessory accessories earring earrings clip hairpin pin button buttons badge pendant necklace bracelet brooch decoration ornament jewellery jewelry mask glassesframe 饰 飾 头饰 頭飾 配件 饰品 飾品 发饰 髪飾 髮飾 腰饰 手饰 颈饰 耳饰 臂环 腿环 腿環 发环 肩章 扣子 扣 发卡 头带 腕章 角 髪花 帽子徽 手甲繩 花飾 肩披扣'),
    'WEAPON': Look('道具 · 武器与装备', (.354,.404,.578), .046, 1.102, .079, .23, .78,
        'weapon blade sword dagger gun cannon arrow spear staff scythe wand shield bow 武器 刀 剑 劍 匕首 弓 箭 杖 炮 枪 刃 长剑 刀刃 枪械 法杖'),
    'PAPER': Look('道具 · 书与纸张', (.73,.691,.727), -.057, 1.035, .008, 0, .32,
        'paper book books page pages letter parchment poster envelope 书 書 紙 纸 書本 书本 魔法书 书页 信封 纸张 贴纸 证明'),
    'PROP': Look('道具 · 器物与载具', (.48,.529,.689), .006, 1.052, .034, .056, .64,
        'prop props camera pen pencil luggage suitcase microphone instrument carriage locomotive train vehicle car 载具 车辆 道具 相机 麦克风 麥克風 笔内 笔外 尺 彩球 電子寵物蛋'),
    'GLASS': Look('特殊 · 玻璃与镜片', (.79,.85,.96), -.248, 1.024, .147, .337, 0,
        'glass glasses lens lenses shades sunglasses crystalglass goggles 玻璃 透明玻璃 眼镜 墨镜 镜片 玻璃窗 镜面'),
    'GEM': Look('特殊 · 宝石与水晶', (.33,.497,.751), .119, 1.23, .176, .592, .53,
        'gem gems gemstone crystal emerald ruby sapphire diamond jewel pearl jade 宝石 寶石 水晶 珍珠 青玉 玉石 寶珠 宝珠 珠飾 钻石 粉晶'),
    'EMISSION': Look('特殊 · 发光与灯牌', (1,1,1), 0, 1, 0, 0, 0,
        'emission emissive neon glow led luminous halo screen fire flame 发光 光效 灯牌 霓虹 屏幕 光环 天環 灯带 火焰 灯泡'),
    'TRANSPARENT': Look('特殊 · 透明与薄膜', (.842,.875,.945), -.23, 1.015, .048, .051, 0,
        'transparent transparency translucent decal film cutout opacity alpha 透明 半透明 薄膜 透片 透明层 涙 眼泪 泪水'),
    'PLASTIC': Look('特殊 · 塑料与橡胶', (.51,.504,.675), -.018, 1.068, .065, .134, .65,
        'plastic plastics rubber vinyl silicone resin 塑料 橡胶 树脂 塑胶 硅胶'),
    'ROCK': Look('环境 · 山石与岩壁', (.491,.553,.697), .029, 1.055, 0, 0, 0,
        'rock rocks stone stones cliff granite slate basalt boulder pebble cobble mountainrock 岩 石 山石 岩石 石头 岩壁 悬崖 峭壁 山岩 石材 岩层'),
    'WOOD': Look('环境 · 木材与树干', (.53,.454,.494), -.029, 1.072, .008, .007, .12,
        'wood wooden trunk bark log timber plank lumber woodgrain 木 木材 木板 木头 树干 树皮 木纹 木门 木质 木桩'),
    'SNOW': Look('环境 · 雪', (.707,.814,.984), -.22, 1.034, .037, .039, 0,
        'snow snowfield snowfall snowflake snowy frost 雪 积雪 雪地 白雪 雪花 雪山 冰霜'),
    'ICE': Look('环境 · 冰', (.434,.698,.949), -.07, 1.076, .109, .277, .1,
        'ice glacier icicle frozen 冰 冰川 冰层 冰块 冰面 冰晶'),
    'FOG': Look('环境 · 雾与烟', (.84,.884,.953), -.26, 1, 0, 0, 0,
        'fog mist haze smoke dust vapor 雾 霧 烟 云雾 烟雾 迷雾 雾气 薄雾 蒸汽'),
    'GRASS': Look('环境 · 草地', (.429,.627,.543), -.137, 1.098, .012, 0, 0,
        'grass grassland lawn grassblade reeds clover turf 草 草地 草坪 小草 牧草 芦苇'),
    'FLOWER': Look('环境 · 花与花瓣', (.669,.507,.676), -.18, 1.109, .037, .011, .15,
        'flower flowers petal petals blossom rose bloom 花 花朵 花瓣 花丛 鲜花 樱花'),
}

ENV = {'BUILDING','LAND','FOLIAGE','WATER','CLOUD','ROCK','WOOD','SNOW','ICE','GRASS','FLOWER'}
FLAT = {'SKY','INK','EXPRESSION','EMISSION'}
ORDER = ('EXPRESSION','INK','TEETH','MOUTH','SCLERA','GEM','GLASS','METAL','EMISSION','LACE',
         'STOCKING','LEATHER','SILK','FUR','ACCESSORY','FEATHER','WEAPON','PAPER','PROP','PLASTIC',
         'EYE','HAIR','CLOTH','FACE','SKIN','ICE','SNOW','FOG','WOOD','GRASS','FLOWER','FOLIAGE',
         'CLOUD','SKY','WATER','ROCK','BUILDING','LAND','TRANSPARENT')

# Numeric values are independent of the grouping and visual order of menu items.
_IDS = {key:i for i,key in enumerate(LOOKS,1)}
_MENU = ('FACE','SKIN','EYE','SCLERA','INK','MOUTH','TEETH','EXPRESSION','HAIR','FUR','FEATHER',
         'CLOTH','LEATHER','SILK','LACE','STOCKING','ACCESSORY','METAL','WEAPON','PAPER','PROP',
         'GEM','GLASS','TRANSPARENT','EMISSION','PLASTIC','BUILDING','LAND','ROCK','WOOD',
         'FOLIAGE','GRASS','FLOWER','SNOW','ICE','WATER','SKY','CLOUD','FOG','GENERAL')
CATEGORIES = [('AUTO','自动分类 · 材质名优先','自动分类保留已指定的槽。智能推断会综合物理参数、实际纹理、部件位置和骨架，证据不足时保留通用分类',0)] + [
    (key,LOOKS[key].label,'按此风格处理当前范围内的材质槽',_IDS[key]) for key in _MENU]

# Multi-character CJK words may be embedded in descriptive names. Matching a
# single character inside a phrase would misread 铁道, 海面, 宝石 and 发饰.
_EXACT = {}
_PHRASES = {}
_ATLAS_DETAILS = {
    '瞳孔':'EYE','安全裤':'CLOTH','袖球':'CLOTH','腿紋':'EXPRESSION','腿纹':'EXPRESSION',
    '后花':'ACCESSORY','後花':'ACCESSORY','海星':'ACCESSORY','腿海星':'ACCESSORY','海星饰品':'ACCESSORY',
    '裝飾':'ACCESSORY','髮帶':'SILK','泪':'TRANSPARENT','发尾':'HAIR','眼睛高光':'EXPRESSION',
    '长靴':'CLOTH','短靴':'CLOTH','衣袖':'CLOTH','长裙':'CLOTH','短裙':'CLOTH',
    '长裤':'CLOTH','短袖':'CLOTH','长袖':'CLOTH','布料':'CLOTH','布匹':'CLOTH',
    '武士刀':'WEAPON','刀剑':'WEAPON','大剑':'WEAPON','剑鞘':'WEAPON',
    '兽毛':'FUR','鬃毛':'FUR','羽绒':'FUR','白发':'HAIR','黑发':'HAIR',
    '水体':'WATER','海洋':'WATER','湖面':'WATER','池水':'WATER','湖':'WATER','河':'WATER',
    '木屋':'WOOD','墙体':'BUILDING','砖墙':'BUILDING','外墙':'BUILDING','房子':'BUILDING',
    '砖石':'ROCK','石子':'ROCK','山体':'ROCK','天穹':'SKY','雪景':'SNOW','雪地':'SNOW',
}
for _key in ORDER:
    _words=LOOKS[_key].words.split()
    _EXACT[_key]=set(_words)
    _PHRASES[_key]=tuple(w for w in _words if len(w)>1 and not w.isascii())
_CJK = re.compile(r'[一-鿿ぁ-んァ-ヶ]+')
def _tokenize(name):
    split=re.sub(r'([a-z])([A-Z])', r'\1 \2',name)
    split=re.sub(r'([A-Z])([A-Z][a-z])',r'\1 \2',split)
    tokens=set(re.findall(r'[a-z]+',split.lower()))
    tokens.update(re.findall(r'[a-z]+',name.lower()))
    tokens.update(_CJK.findall(name))
    return tokens

@lru_cache(maxsize=8192)
def guess(name):
    name=unicodedata.normalize('NFKC',name or '').strip()
    if not name:
        return None
    # Material swatches may carry a descriptive suffix, e.g. "Rock • Sea stacks".
    if '•' in name:
        prefix=name.partition('•')[0].strip().upper()
        if prefix in ENV or prefix in {'SKY','FOG'}:
            return prefix
    tokens=_tokenize(name)
    if name.replace(' ','') in {'><','>_<'}:
        return 'EXPRESSION'
    if ('eye' in tokens or 'eyes' in tokens) and (tokens & {'highlight','hl','shine','glint'}):
        return 'EXPRESSION'
    if 'eye' in tokens and 'white' in tokens:
        return 'SCLERA'
    if 'hair' in tokens and tokens.intersection({'bow','band','tie','pin','ornament','clip','accessory'}):
        return 'ACCESSORY'
    if re.search(r'(?:衣|饰|飾|鞋子|鞋|套|腕|裙|链|鏈|體|甲)[金铁鐵](?![道路])',name) or '金龍' in name:
        return 'METAL'
    if '肩披扣' in name or '手甲繩' in name:
        return 'ACCESSORY'
    if '衣侧链' in name:
        return 'METAL'
    if '飾' in name or '饰' in name:
        # Material-specific modifiers on ornaments take precedence below.
        tokens.add('饰')
    if any(w in name for w in ('发卡','髪花','髪飾','尾饰')):
        tokens.add('饰')
    if name.endswith('透') or name.endswith('透+'):
        return 'TRANSPARENT'
    if '旗面' in name or '衣N' in name:
        return 'CLOTH'
    for token in _CJK.findall(name):
        if token in _ATLAS_DETAILS:
            return _ATLAS_DETAILS[token]
    for k in ORDER:
        if tokens & _EXACT[k] or any(w in name for w in _PHRASES[k]):
            return k
    if any(w in name for w in ('髪','髮')):
        return 'HAIR'
    return None

def _texture_names(mat,p):
    # Restrict hints to the actual color input. The first image in a material
    # can be a packed normal, toon ramp, roughness or sphere map.
    if not p:
        return
    def image_name(n):
        image=getattr(n,'image',None)
        value=getattr(image,'filepath','') or getattr(image,'name','')
        return re.split(r'[\\/]',value)[-1].rsplit('.',1)[0]
    name='Base Tex' if p.type=='GROUP' else 'Base Color'
    color=p.inputs.get(name) or p.inputs.get('Color')
    if color and color.is_linked:
        source=color.links[0].from_node
        for _ in range(6):
            if source.type=='TEX_IMAGE':
                yield image_name(source)
                return
            if source.type!='REROUTE' or not source.inputs[0].is_linked:
                break
            source=source.inputs[0].links[0].from_node
    if mat and p.type=='GROUP' and mat.node_tree:
        base=mat.node_tree.nodes.get('mmd_base_tex')
        if base:
            yield image_name(base)

def classify(obj,mat,principled):
    if mat:
        preset=getattr(mat,'get',lambda k:None)('_di_swatch')
        if preset in LOOKS:
            return preset
        label=guess(mat.name)
        if label=='SKIN' and guess(getattr(obj,'name',''))=='FACE' and not (principled and principled.type=='GROUP'):
            return 'FACE'
        if label:
            return label
    p=principled
    if p:
        if p.type=='GROUP':
            props=getattr(mat,'mmd_material',None)
            for key in ('name_j','name_e'):
                label=guess(getattr(props,key,''))
                if label:
                    return label
        if p.type in {'BSDF_GLASS','BSDF_REFRACTION'}:
            return 'GLASS'
        if p.type=='EMISSION':
            return 'EMISSION'
        if p.type in {'BSDF_TRANSPARENT','BSDF_TRANSLUCENT'}:
            return 'TRANSPARENT'
        if p.type in {'BSDF_METALLIC','BSDF_ANISOTROPIC','BSDF_GLOSSY'}:
            return 'METAL'
        if p.type in {'BSDF_HAIR','BSDF_HAIR_PRINCIPLED'}:
            return 'HAIR'
        if p.type in {'VOLUME_SCATTER','VOLUME_ABSORPTION','PRINCIPLED_VOLUME'}:
            return 'FOG'
        for field,key in [('Transmission Weight','GLASS'),('Metallic','METAL')]:
            socket=p.inputs.get(field)
            if socket and not socket.is_linked and socket.default_value>.65:
                return key
        for name in _texture_names(mat,p):
            label=guess(name)
            if label:
                return label
        if p.type=='GROUP':
            # Whole MMD meshes often carry a franchise name, not a material role.
            return 'GENERAL'
    return guess(getattr(obj,'name','')) or 'GENERAL'
