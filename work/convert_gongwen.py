# -*- coding: utf-8 -*-
"""将研究报告转换为公文格式（GB/T 9704）：样式、页面、页码、标题层级。"""
import sys, re
from lxml import etree

SKILL_VERIFY = "/Users/jerrywu/Library/Application Support/kimi-desktop/daimon-share/daimon/runtime/kimi-code/home/plugins/managed/kimi-word/skills/kimi-word/scripts/verify"
sys.path.insert(0, SKILL_VERIFY)
from ooxml_order import insert_ord, ensure_child  # noqa: E402

ROOT = "/Users/jerrywu/Documents/第46届海淀区青少年科技创新大赛/自适应约束工作流研究/work/unpacked"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocuments/2006/relationships"
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
XML = "http://www.w3.org/XML/1998/namespace"

def qn(tag):
    p, t = tag.split(":")
    return {"w": W, "r": R, "w14": W14, "xml": XML}[p] + "}" + t if False else "{%s}%s" % ({"w": W, "r": R, "w14": W14, "xml": XML}[p], t)

def E(tag, **attrs):
    el = etree.SubElement(etree.Element(qn("w:dummy")), tag.split(":")[1] if False else "")
    return None

def mk(tag, **attrs):
    """Create element like <w:tag a:val=...>."""
    el = etree.Element(qn(tag))
    for k, v in attrs.items():
        el.set(qn(k) if ":" in k else k, str(v))
    return el

def sub(parent, tag, **attrs):
    el = mk(tag, **attrs)
    parent.append(el)
    return el

def clear_children(el, names):
    for ch in list(el):
        if etree.QName(ch).localname in names and etree.QName(ch).namespace == W:
            el.remove(ch)

def rebuild_style_rpr(style_el, spec):
    """spec: list of (tag, attrs) in schema order for w:rPr."""
    for old in style_el.findall(qn("w:rPr")):
        style_el.remove(old)
    rpr = mk("w:rPr")
    for tag, attrs in spec:
        sub(rpr, tag, **attrs)
    style_el.append(rpr)

def rebuild_style_ppr(style_el, spec):
    for old in style_el.findall(qn("w:pPr")):
        style_el.remove(old)
    ppr = mk("w:pPr")
    for tag, attrs in spec:
        sub(ppr, tag, **attrs)
    style_el.append(ppr)

def style_by_id(root, sid):
    for s in root.findall(qn("w:style")):
        if s.get(qn("w:styleId")) == sid:
            return s
    raise KeyError("style not found: " + sid)

TF = {"w:ascii": "Times New Roman", "w:hAnsi": "Times New Roman", "w:cs": "Times New Roman"}

# ---------------------------------------------------------------- styles.xml
st_tree = etree.parse(ROOT + "/word/styles.xml")
st = st_tree.getroot()
dd = st.find(qn("w:docDefaults"))
# docDefaults rPr: 仿宋 三号
rprd = dd.find(qn("w:rPrDefault") + "/" + qn("w:rPr"))
clear_children(rprd, ["rFonts", "sz", "szCs", "lang"])
rf = mk("w:rFonts", **{"w:ascii": TF["w:ascii"], "w:hAnsi": TF["w:hAnsi"], "w:cs": TF["w:cs"], "w:eastAsia": "仿宋", "w:hint": "eastAsia"})
sz = mk("w:sz", **{"w:val": "32"}); szCs = mk("w:szCs", **{"w:val": "32"})
lang = mk("w:lang", **{"w:val": "en-US", "w:eastAsia": "zh-CN", "w:bidi": "ar-SA"})
for el in (rf, sz, szCs, lang):
    insert_ord(rprd, el)
# docDefaults pPr: 行距固定值29磅，段后0
pprd = dd.find(qn("w:pPrDefault") + "/" + qn("w:pPr"))
clear_children(pprd, ["spacing"])
sp = mk("w:spacing", **{"w:before": "0", "w:after": "0", "w:line": "580", "w:lineRule": "exact"})
insert_ord(pprd, sp)

LINE29 = ("w:spacing", {"w:before": "0", "w:after": "0", "w:line": "580", "w:lineRule": "exact"})

# BodyText: 仿宋三号、两端对齐（首行缩进在段落级直接设置，避免污染 Compact 列表）
s = style_by_id(st, "BodyText")
rebuild_style_ppr(s, [LINE29, ("w:jc", {"w:val": "both"})])
rebuild_style_rpr(s, [])

# Compact（列表/表格段）：清除首行缩进继承
s = style_by_id(st, "Compact")
rebuild_style_ppr(s, [
    ("w:spacing", {"w:before": "36", "w:after": "36", "w:line": "580", "w:lineRule": "exact"}),
    ("w:ind", {"w:firstLine": "0", "w:firstLineChars": "0"}),
])
rebuild_style_rpr(s, [])

# Heading1 = 公文标题：宋体加粗二号、居中
s = style_by_id(st, "Heading1")
rebuild_style_ppr(s, [
    ("w:keepNext", {}), ("w:keepLines", {}),
    ("w:spacing", {"w:before": "0", "w:after": "560", "w:line": "580", "w:lineRule": "exact"}),
    ("w:jc", {"w:val": "center"}),
    ("w:outlineLvl", {"w:val": "0"}),
])
rebuild_style_rpr(s, [
    ("w:rFonts", {"w:ascii": TF["w:ascii"], "w:hAnsi": TF["w:hAnsi"], "w:cs": TF["w:cs"], "w:eastAsia": "宋体", "w:hint": "eastAsia"}),
    ("w:b", {}), ("w:bCs", {}),
    ("w:sz", {"w:val": "44"}), ("w:szCs", {"w:val": "44"}),
])

# Heading2 = 一级标题：黑体三号、首行缩进两字
s = style_by_id(st, "Heading2")
rebuild_style_ppr(s, [
    ("w:keepNext", {}), ("w:keepLines", {}),
    LINE29,
    ("w:ind", {"w:firstLine": "640", "w:firstLineChars": "200"}),
    ("w:jc", {"w:val": "both"}),
    ("w:outlineLvl", {"w:val": "1"}),
])
rebuild_style_rpr(s, [
    ("w:rFonts", {"w:ascii": TF["w:ascii"], "w:hAnsi": TF["w:hAnsi"], "w:cs": TF["w:cs"], "w:eastAsia": "黑体", "w:hint": "eastAsia"}),
    ("w:b", {"w:val": "0"}), ("w:bCs", {"w:val": "0"}),
    ("w:sz", {"w:val": "32"}), ("w:szCs", {"w:val": "32"}),
])

# Heading3 = 二级标题：楷体三号、首行缩进两字
s = style_by_id(st, "Heading3")
rebuild_style_ppr(s, [
    ("w:keepNext", {}), ("w:keepLines", {}),
    LINE29,
    ("w:ind", {"w:firstLine": "640", "w:firstLineChars": "200"}),
    ("w:jc", {"w:val": "both"}),
    ("w:outlineLvl", {"w:val": "2"}),
])
rebuild_style_rpr(s, [
    ("w:rFonts", {"w:ascii": TF["w:ascii"], "w:hAnsi": TF["w:hAnsi"], "w:cs": TF["w:cs"], "w:eastAsia": "楷体", "w:hint": "eastAsia"}),
    ("w:b", {"w:val": "0"}), ("w:bCs", {"w:val": "0"}),
    ("w:sz", {"w:val": "32"}), ("w:szCs", {"w:val": "32"}),
])

# TOC Heading 归一：黑体三号左对齐
s = style_by_id(st, "TOCHeading")
rebuild_style_ppr(s, [
    ("w:keepNext", {}), ("w:keepLines", {}),
    ("w:spacing", {"w:before": "0", "w:after": "280", "w:line": "580", "w:lineRule": "exact"}),
    ("w:jc", {"w:val": "left"}),
    ("w:outlineLvl", {"w:val": "9"}),
])
rebuild_style_rpr(s, [
    ("w:rFonts", {"w:ascii": TF["w:ascii"], "w:hAnsi": TF["w:hAnsi"], "w:cs": TF["w:cs"], "w:eastAsia": "黑体", "w:hint": "eastAsia"}),
    ("w:b", {"w:val": "0"}), ("w:bCs", {"w:val": "0"}),
    ("w:sz", {"w:val": "32"}), ("w:szCs", {"w:val": "32"}),
])

# BlockText = 说明/引用段：楷体三号、左右各缩两字
s = style_by_id(st, "BlockText")
rebuild_style_ppr(s, [
    LINE29,
    ("w:ind", {"w:firstLine": "640", "w:firstLineChars": "200", "w:left": "640", "w:right": "640"}),
])
rebuild_style_rpr(s, [
    ("w:rFonts", {"w:ascii": TF["w:ascii"], "w:hAnsi": TF["w:hAnsi"], "w:cs": TF["w:cs"], "w:eastAsia": "楷体", "w:hint": "eastAsia"}),
])

# SourceCode = 附录代码块：小四 Courier New、左缩两字、允许换行
s = style_by_id(st, "SourceCode")
rebuild_style_ppr(s, [
    LINE29,
    ("w:ind", {"w:left": "640", "w:firstLine": "0", "w:firstLineChars": "0"}),
])
rebuild_style_rpr(s, [
    ("w:rFonts", {"w:ascii": "Courier New", "w:hAnsi": "Courier New", "w:cs": "Courier New", "w:eastAsia": "仿宋"}),
    ("w:sz", {"w:val": "24"}), ("w:szCs", {"w:val": "24"}),
])

# Table 样式：三线表（上下粗线、表头下细线）、小四仿宋
s = style_by_id(st, "Table")
tblpr = s.find(qn("w:tblPr"))
clear_children(tblpr, ["tblBorders"])
tb = mk("w:tblBorders")
for edge, szv in (("top", "12"), ("bottom", "12")):
    sub(tb, "w:" + edge, **{"w:val": "single", "w:sz": szv, "w:space": "0", "w:color": "auto"})
for edge in ("left", "right", "insideH", "insideV"):
    sub(tb, "w:" + edge, **{"w:val": "none", "w:sz": "0", "w:space": "0", "w:color": "auto"})
insert_ord(tblpr, tb)
firstrow = s.find(qn("w:tblStylePr") + "/" + qn("w:tcPr") + "/" + qn("w:tcBorders") + "/" + qn("w:bottom"))
if firstrow is not None:
    firstrow.set(qn("w:val"), "single"); firstrow.set(qn("w:sz"), "6"); firstrow.set(qn("w:color"), "auto")
for old in s.findall(qn("w:rPr")):
    s.remove(old)
rpr = mk("w:rPr")
sub(rpr, "w:rFonts", **{"w:ascii": TF["w:ascii"], "w:hAnsi": TF["w:hAnsi"], "w:cs": TF["w:cs"], "w:eastAsia": "仿宋"})
sub(rpr, "w:sz", **{"w:val": "24"}); sub(rpr, "w:szCs", **{"w:val": "24"})
s.append(rpr)

st_tree.write(ROOT + "/word/styles.xml", xml_declaration=True, encoding="UTF-8", standalone=True)
print("styles.xml done")

# ---------------------------------------------------------------- settings.xml
se_tree = etree.parse(ROOT + "/word/settings.xml")
se = se_tree.getroot()
if se.find(qn("w:evenAndOddHeaders")) is None:
    insert_ord(se, mk("w:evenAndOddHeaders"))
se_tree.write(ROOT + "/word/settings.xml", xml_declaration=True, encoding="UTF-8", standalone=True)
print("settings.xml done")

# ---------------------------------------------------------------- footers
FTR_RPR = ('<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman" '
           'w:eastAsia="宋体"/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr>')

def footer_xml(jc, lead, trail):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<w:ftr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:p><w:pPr><w:jc w:val="%s"/></w:pPr>'
            '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>'
            '<w:r>%s<w:fldChar w:fldCharType="begin"/></w:r>'
            '<w:r>%s<w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
            '<w:r>%s<w:fldChar w:fldCharType="separate"/></w:r>'
            '<w:r>%s<w:t>1</w:t></w:r>'
            '<w:r>%s<w:fldChar w:fldCharType="end"/></w:r>'
            '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>'
            '</w:p></w:ftr>' % (jc, FTR_RPR, lead, FTR_RPR, FTR_RPR, FTR_RPR, FTR_RPR, FTR_RPR, FTR_RPR, trail))

# 奇数页：右空一字；偶数页：左空一字（一字线 — N —）
with open(ROOT + "/word/footer1.xml", "w", encoding="utf-8") as f:
    f.write(footer_xml("right", "\u2014 ", " \u2014\u3000"))
with open(ROOT + "/word/footer2.xml", "w", encoding="utf-8") as f:
    f.write(footer_xml("left", "\u3000\u2014 ", " \u2014"))
print("footers done")

# ---------------------------------------------------------------- content types & rels
ct = open(ROOT + "/[Content_Types].xml", encoding="utf-8").read()
add = ('<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml" />'
       '<Override PartName="/word/footer2.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml" />')
if "footer1.xml" not in ct:
    ct = ct.replace("</Types>", add + "</Types>")
    open(ROOT + "/[Content_Types].xml", "w", encoding="utf-8").write(ct)

rels = open(ROOT + "/word/_rels/document.xml.rels", encoding="utf-8").read()
if "rId9" not in rels:
    add = ('<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Id="rId9" Target="footer1.xml" />'
           '<Relationship Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Id="rId10" Target="footer2.xml" />')
    rels = rels.replace("</Relationships>", add + "</Relationships>")
    open(ROOT + "/word/_rels/document.xml.rels", "w", encoding="utf-8").write(rels)
print("content types & rels done")

# ---------------------------------------------------------------- document.xml
doc_tree = etree.parse(ROOT + "/word/document.xml")
doc = doc_tree.getroot()
body = doc.find(qn("w:body"))
sectpr = body.find(qn("w:sectPr"))

# 页面：A4，上3.7 下3.5 左2.8 右2.6 cm（GB/T 9704 版心 156×225mm）
if sectpr.find(qn("w:pgSz")) is None:
    insert_ord(sectpr, mk("w:pgSz", **{"w:w": "11906", "w:h": "16838"}))
if sectpr.find(qn("w:pgMar")) is None:
    insert_ord(sectpr, mk("w:pgMar", **{"w:top": "2098", "w:right": "1474", "w:bottom": "1984", "w:left": "1587",
                                        "w:header": "851", "w:footer": "851", "w:gutter": "0"}))
if sectpr.find(qn("w:footerReference")) is None:
    fr1 = mk("w:footerReference", **{"w:type": "default"}); fr1.set(qn("r:id"), "rId9")
    fr2 = mk("w:footerReference", **{"w:type": "even"}); fr2.set(qn("r:id"), "rId10")
    insert_ord(sectpr, fr1)
    insert_ord(sectpr, fr2)

def by_paraid(pid):
    for p in body.iter(qn("w:p")):
        if p.get(qn("w14:paraId")) == pid:
            return p
    raise KeyError("paraId not found: " + pid)

def para_text(p):
    return "".join(t.text or "" for t in p.iter(qn("w:t")))

def replace_prefix(p, n_old, new):
    nodes = [t for t in p.iter(qn("w:t"))]
    rem, first = n_old, True
    for t in nodes:
        s = t.text or ""
        if rem <= 0:
            break
        cut = min(len(s), rem)
        s2 = s[cut:]
        rem -= cut
        if first:
            s2 = new + s2
            first = False
        t.text = s2
        t.set(qn("xml:space"), "preserve")
    assert rem == 0, "prefix not fully consumed"

def set_ind(p, first_line=None, first_line_chars=None, left=None, right=None):
    ppr = ensure_child(p, "pPr")
    ind = ppr.find(qn("w:ind"))
    if ind is None:
        ind = mk("w:ind")
        insert_ord(ppr, ind)
    if first_line is not None:
        ind.set(qn("w:firstLine"), str(first_line))
    if first_line_chars is not None:
        ind.set(qn("w:firstLineChars"), str(first_line_chars))
    if left is not None:
        ind.set(qn("w:left"), str(left))
    if right is not None:
        ind.set(qn("w:right"), str(right))
    return ind

def set_jc(p, val):
    ppr = ensure_child(p, "pPr")
    jc = ppr.find(qn("w:jc"))
    if jc is None:
        jc = mk("w:jc")
        insert_ord(ppr, jc)
    jc.set(qn("w:val"), val)

def run_rpr(r):
    """Get/create the run's rPr as its first child (insert_ord has no model for w:r)."""
    rpr = r.find(qn("w:rPr"))
    if rpr is None:
        rpr = mk("w:rPr")
        r.insert(0, rpr)
    return rpr

def set_run_props(p, b=None, eastasia=None, ascii_font=None, size=None):
    for r in p.findall(qn("w:r")):
        rpr = run_rpr(r)
        clear_children(rpr, ["b", "bCs", "rFonts", "sz", "szCs", "color"])
        if ascii_font or eastasia:
            f = mk("w:rFonts")
            f.set(qn("w:ascii"), ascii_font or "Times New Roman")
            f.set(qn("w:hAnsi"), ascii_font or "Times New Roman")
            f.set(qn("w:cs"), ascii_font or "Times New Roman")
            if eastasia:
                f.set(qn("w:eastAsia"), eastasia)
            insert_ord(rpr, f)
        if b is not None:
            insert_ord(rpr, mk("w:b", **{"w:val": "1" if b else "0"}))
            insert_ord(rpr, mk("w:bCs", **{"w:val": "1" if b else "0"}))
        if size:
            insert_ord(rpr, mk("w:sz", **{"w:val": str(size)}))
            insert_ord(rpr, mk("w:szCs", **{"w:val": str(size)}))

# 标题区：副标题/参赛信息居中
p = by_paraid("4F2A2422")  # 副标题（Heading2）
set_jc(p, "center")
set_ind(p, first_line=0, first_line_chars=0)
set_run_props(p, b=False, eastasia="楷体", size=32)

p = by_paraid("63874AB0")  # 大赛名称行（FirstParagraph，原加粗）
set_jc(p, "center")
set_ind(p, first_line=0, first_line_chars=0)
set_run_props(p, b=False)

for pid in ("36740CAA", "7189051E"):  # 参赛学生/日期行（BodyText）
    p = by_paraid(pid)
    set_jc(p, "center")
    set_ind(p, first_line=0, first_line_chars=0)

# 正文段落（BodyText/FirstParagraph）：首行缩进两字符
n_body = 0
for p in body.findall(qn("w:p")):
    ppr = p.find(qn("w:pPr"))
    style_val = None
    if ppr is not None:
        ps = ppr.find(qn("w:pStyle"))
        if ps is not None:
            style_val = ps.get(qn("w:val"))
    if style_val in ("BodyText", "FirstParagraph"):
        set_ind(p, first_line=640, first_line_chars=200)
        n_body += 1
print("body paragraphs indented:", n_body)

# 表格内文字：固定为小四（防止继承三号导致表格溢出）
n_runs = 0
for tbl in body.iter(qn("w:tbl")):
    for r in tbl.iter(qn("w:r")):
        rpr = run_rpr(r)
        clear_children(rpr, ["sz", "szCs"])
        insert_ord(rpr, mk("w:sz", **{"w:val": "24"}))
        insert_ord(rpr, mk("w:szCs", **{"w:val": "24"}))
        n_runs += 1
    for p in tbl.iter(qn("w:p")):
        ppr = p.find(qn("w:pPr"))
        if ppr is not None:
            rpr = ppr.find(qn("w:rPr"))
            if rpr is not None:
                clear_children(rpr, ["sz", "szCs"])
                insert_ord(rpr, mk("w:sz", **{"w:val": "24"}))
                insert_ord(rpr, mk("w:szCs", **{"w:val": "24"}))
print("table runs resized:", n_runs)

# 章节号改为公文层级：一、 / （一）
H2 = {
    "1926379A": "一、",   # 1. 问题与方案
    "19D5D576": "二、",   # 2. 为什么 C4 在工程上更优
    "6D5A7AB8": "三、",   # 3. 实验设计
    "4B62933A": "四、",   # 4. 结果
    "485B722A": "五、",   # 5. 讨论
    "013F83E2": "六、",   # 6. 结论与建议
    "17740888": "七、",   # 7. 答辩口径（建议）
}
H3_GROUPS = [
    ["49B1146C", "48F53258", "6CCC4D74", "6E209730"],
    ["4E7A3166", "7AD12F3C", "7C78EE4C", "3934C50E", "0F5B36A8"],
    ["5D1B06CE", "3EBC75F8", "2D551FC4", "081E3516", "1C3A064C"],
    ["51CADD2E", "4E66068E", "21919B7A", "03AD5276", "21B0DCD8", "5F9DFEF2"],
    ["6CFAED20", "58719884", "47CA36B2", "0C1937D2", "6908C80C"],
    ["549B4C50", "75A3D506", "54F078A0"],
]
CN = "一二三四五六七八九十"

for pid, prefix in H2.items():
    p = by_paraid(pid)
    txt = para_text(p)
    m = re.match(r"^\s*(\d+)\.\s*", txt)
    assert m, (pid, txt[:30])
    replace_prefix(p, m.end(), prefix)
    print("H2", pid, repr(txt[:12]), "->", repr(para_text(p)[:12]))

for group in H3_GROUPS:
    for i, pid in enumerate(group):
        p = by_paraid(pid)
        txt = para_text(p)
        m = re.match(r"^\s*\d+\.\d+\s*", txt)
        assert m, (pid, txt[:30])
        replace_prefix(p, m.end(), "（%s）" % CN[i])
        print("H3", pid, repr(txt[:14]), "->", repr(para_text(p)[:14]))

# 删除标题上方的空目录占位符（公文格式不适用；该 SDT 内仅有空 TOC 域，无实际内容）
removed_toc = False
for sdt in body.findall(qn("w:sdt")):
    gal = sdt.find(qn("w:sdtPr") + "/" + qn("w:docPartObj") + "/" + qn("w:docPartGallery"))
    if gal is not None and gal.get(qn("w:val")) == "Table of Contents":
        body.remove(sdt)
        removed_toc = True
print("empty TOC placeholder removed:", removed_toc)

doc_tree.write(ROOT + "/word/document.xml", xml_declaration=True, encoding="UTF-8", standalone=True)
print("document.xml done")
print("ALL DONE")
