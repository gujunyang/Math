#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""math-tutor-os 自检脚本（R22，结构精简版）。

用法（在 Math 仓库根或 math-tutor-os 内均可）：
    python -X utf8 系统/05_工具/自检.py

校验项（课程无关）：
  1. progress.json / habits.jsonl 合法性
  2. 概念登记表 ↔ progress.json 一致（id / 优先级 / 状态 / 顺序）
  3. 板书索引指向的文件存在
  4. 会话 ID 合法、唯一、不超过计数器；current_session_id 允许为 null
  5. SKILL.md 与 skill_metadata.yaml 版本号一致
  6. 受保护文件存在
  7. 复习队列里的 concept id 在登记表中；日期可解析
  8. 活跃 学习内容/** 不出现旧课关键词
  9. 新课配置文件存在
 10. 课表课号不重复；若课程信息声明总课数，则行数一致
 11. git 未跟踪关键文件提醒（通用版）
 12. 冷存储：活跃 学习内容/** 不链接 _archive/；progress 只在 legacy 中保留归档路径
 13. 归档隔离：_archive/ 不进入板书索引、复习队列
 14. 结构精简：旧编号目录不存在；新编号目录存在
 15. 活跃文件不出现旧编号路径（排除归档、历史变更记录、历史迁移 Prompt、本脚本）
 16. 本轮 AISC5020 已执行统一模板的板书格式

退出码：0 = 全绿；1 = 有错。
"""
import json
import os
import re
import subprocess
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# ROOT = .../math-tutor-os
REPO_ROOT = os.path.dirname(ROOT)

errors = []
warns = []


def p(*parts):
    return os.path.join(ROOT, *parts)


def err(msg):
    errors.append(msg)


def warn(msg):
    warns.append(msg)


def rel(path):
    return os.path.relpath(path, ROOT)


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


# ---- 1. JSON / JSONL -------------------------------------------------------
progress_path = p("系统", "01_学习进度", "progress.json")
reg_path = p("学习内容", "01_学习计划", "概念登记表.md")
habits_path = p("系统", "02_学习习惯", "habits.jsonl")

progress = None
try:
    with open(progress_path, encoding="utf-8") as f:
        progress = json.load(f)
except Exception as e:
    err(f"progress.json 无法解析: {e}")

if os.path.exists(habits_path):
    with open(habits_path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            if line.strip():
                try:
                    json.loads(line)
                except Exception as e:
                    err(f"habits.jsonl 第 {i} 行非法 JSON: {e}")
else:
    warn("habits.jsonl 不存在（可接受，首次运行）")


# ---- 2. 登记表 ↔ progress ------------------------------------------------
def parse_registry(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            m = re.match(
                r"\|\s*([a-z_]+)\s*\|\s*([^|]+?)\s*\|\s*(必学|掌握|了解)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|",
                line,
            )
            if m:
                rows.append(
                    {
                        "id": m.group(1),
                        "name": m.group(2),
                        "priority": m.group(3),
                        "status": m.group(5).strip(),
                    }
                )
    return rows


reg = []
if progress is not None and os.path.exists(reg_path):
    reg = parse_registry(reg_path)
    concepts = progress.get("concepts", [])
    if not isinstance(concepts, list):
        err("progress.json 的 concepts 不是列表")
        concepts = []
    pid = [c.get("id") for c in concepts if isinstance(c, dict)]
    rid = [r["id"] for r in reg]
    if set(pid) != set(rid):
        err(
            "概念集合不一致: 仅登记表=%s；仅progress=%s"
            % (sorted(set(rid) - set(pid)), sorted(set(pid) - set(rid)))
        )
    if pid != rid:
        warn("概念顺序不一致（登记表 vs progress）")
    pcmap = {c.get("id"): c for c in concepts if isinstance(c, dict)}
    for r in reg:
        c = pcmap.get(r["id"])
        if not c:
            continue
        if c.get("priority") != r["priority"]:
            err(
                "优先级不一致 %s: 登记表=%s progress=%s"
                % (r["id"], r["priority"], c.get("priority"))
            )
        if c.get("status") != r["status"]:
            err(
                "状态不一致 %s: 登记表=%s progress=%s"
                % (r["id"], r["status"], c.get("status"))
            )


# ---- 3. 板书索引指向存在 --------------------------------------------------
def check_board_index():
    idx = p("学习内容", "04_板书", "00_索引.md")
    if not os.path.exists(idx):
        warn("板书索引不存在")
        return
    for line in read_text(idx).splitlines():
        m = re.search(r"`([^`]+\.md)`", line)
        if m and re.match(r"^S\d+_", m.group(1)):
            target = p("学习内容", "04_板书", m.group(1))
            if not os.path.exists(target):
                err(f"板书索引指向的文件不存在: {m.group(1)}")


check_board_index()


# ---- 4. 会话 ID -----------------------------------------------------------
if progress is not None:
    counter = progress.get("session_counter")
    cur = progress.get("current_session_id")
    idx = progress.get("session_index", [])
    if not isinstance(idx, list):
        err("session_index 不是列表")
        idx = []
    ids = [s.get("id") for s in idx if isinstance(s, dict)]
    if not isinstance(counter, int):
        err("session_counter 缺失或不是整数")
        counter = -1
    if len(ids) != len(set(ids)):
        err("session_index 存在重复会话ID")
    for sid in ids:
        m = re.match(r"S(\d{3})$", sid or "")
        if not m:
            err(f"会话ID 格式非法: {sid}")
        elif int(m.group(1)) > counter:
            err(f"会话ID {sid} 超过 session_counter={counter}")
    if cur in (None, ""):
        if any(s.get("status") == "进行中" for s in idx if isinstance(s, dict)):
            err("current_session_id 为空，但 session_index 中存在“进行中”会话")
    else:
        m = re.match(r"S(\d{3})$", cur)
        if not m:
            err(f"current_session_id 格式非法: {cur}")
        elif cur not in ids:
            err(f"current_session_id={cur} 不在 session_index 中")
        else:
            item = next(s for s in idx if s.get("id") == cur)
            if item.get("status") != "进行中":
                err(f"current_session_id={cur} 状态不是“进行中”: {item.get('status')}")
            if int(m.group(1)) != counter:
                warn(f"current_session_id={cur} 与 session_counter={counter} 不一致")


# ---- 5. 版本号一致 --------------------------------------------------------
skill_md = p("系统", "04_辅导老师", "SKILL.md")
meta = p("系统", "04_辅导老师", "skill_metadata.yaml")


def read_version(path):
    m = re.search(r"^version:\s*(\S+)", read_text(path), re.MULTILINE)
    return m.group(1) if m else None


if os.path.exists(skill_md) and os.path.exists(meta):
    v1 = read_version(skill_md)
    v2 = read_version(meta)
    if v1 and v2 and v1 != v2:
        err(f"版本号不一致: SKILL.md={v1} skill_metadata.yaml={v2}")


# ---- 6. 受保护文件存在 ----------------------------------------------------
PROTECTED = [
    ("系统", "04_辅导老师", "SKILL.md"),
    ("系统", "04_辅导老师", "startup_protocol.md"),
    ("系统", "04_辅导老师", "rules.md"),
    ("系统", "04_辅导老师", "skill_metadata.yaml"),
    ("系统", "01_学习进度", "progress.json"),
    ("学习内容", "01_学习计划", "概念登记表.md"),
    ("系统", "01_学习进度", "系统变更记录.md"),
]
for parts in PROTECTED:
    if not os.path.exists(p(*parts)):
        err("受保护文件缺失: " + "/".join(parts))


# ---- 7. 复习队列 concept id / 日期 ----------------------------------------
def check_date(s, where):
    try:
        datetime.strptime(s, "%Y-%m-%d")
    except Exception:
        err(f"{where} 日期无法解析: {s}")


if progress is not None:
    rq = progress.get("review_queue", [])
    if not isinstance(rq, list):
        err("progress.json 的 review_queue 不是列表")
        rq = []
    rid_set = {r["id"] for r in reg}
    for item in rq:
        if not isinstance(item, dict):
            continue
        if "concept" in item:
            cid = item.get("concept")
            if cid not in rid_set:
                err(f"review_queue 的 concept id 不在登记表: {cid}")
            if item.get("next_review"):
                check_date(item["next_review"], f"review_queue({cid})")
        if item.get("date"):
            check_date(item["date"], "review_queue(date)")

rq_md = p("系统", "01_学习进度", "复习队列.md")
if os.path.exists(rq_md):
    for line in read_text(rq_md).splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 3 and re.match(r"^[a-z][a-z_]+$", cells[0]):
            if cells[0] not in {r["id"] for r in reg}:
                err(f"复习队列.md 的 concept id 不在登记表: {cells[0]}")
            if re.match(r"^\d{4}-\d{2}-\d{2}$", cells[2]):
                check_date(cells[2], f"复习队列.md({cells[0]})")


# ---- 8. 活跃学习内容不出现旧课关键词 --------------------------------------
OLD_KEYWORDS = [
    "AISC5000",
    "2026-10-29",
    "30 课冲刺",
    "30课冲刺",
    "压缩10课",
    "压缩 10 课",
    "期中冲刺",
]
content_root = p("学习内容")
if os.path.isdir(content_root):
    for base, dirs, files in os.walk(content_root):
        dirs[:] = [d for d in dirs if d not in ("_archive", ".git", "__pycache__")]
        for fn in files:
            if not fn.endswith((".md", ".json", ".yaml", ".yml", ".txt")):
                continue
            fp = os.path.join(base, fn)
            try:
                txt = read_text(fp)
            except (UnicodeDecodeError, OSError):
                continue
            for kw in OLD_KEYWORDS:
                if kw in txt:
                    err(f"活跃学习内容出现旧课关键词「{kw}」: {rel(fp)}")


# ---- 9. 新课配置文件存在 -------------------------------------------------
CONFIG_FILES = [
    ("学习内容", "01_学习计划", "课程信息.md"),
    ("学习内容", "01_学习计划", "学习路线.md"),
    ("学习内容", "01_学习计划", "概念登记表.md"),
    ("学习内容", "01_学习计划", "概念优先级.md"),
    ("学习内容", "01_学习计划", "第01–NN课_课表.md"),
    ("学习内容", "02_知识图谱", "知识图谱.md"),
    ("学习内容", "04_板书", "00_索引.md"),
]
for parts in CONFIG_FILES:
    if not os.path.exists(p(*parts)):
        err("新课配置文件缺失: " + "/".join(parts))


# ---- 10. 课表行数 / 课号 --------------------------------------------------
course_info = p("学习内容", "01_学习计划", "课程信息.md")
course_tbl = p("学习内容", "01_学习计划", "第01–NN课_课表.md")
declared_total = None
if os.path.exists(course_info):
    for line in read_text(course_info).splitlines():
        m = re.match(r"\|\s*总课数\s*\|\s*(\d+)\s*\|", line)
        if m:
            declared_total = int(m.group(1))
            break
        m = re.search(r"总课数\s*[：:]\s*(\d+)", line)
        if m:
            declared_total = int(m.group(1))
            break
if os.path.exists(course_tbl):
    lesson_ids = []
    for line in read_text(course_tbl).splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not cells:
            continue
        m = re.match(r"^(?:第\s*)?(\d{1,3})(?:\s*课)?$", cells[0])
        if m:
            lesson_ids.append(int(m.group(1)))
    if len(lesson_ids) != len(set(lesson_ids)):
        err("课表存在重复课号")
    if declared_total is not None and len(lesson_ids) != declared_total:
        err(f"课表行数({len(lesson_ids)}) 与课程信息声明总课数({declared_total}) 不一致")


# ---- 11. git 未跟踪关键文件提醒（通用） -----------------------------------
try:
    out = subprocess.run(
        ["git", "-c", "core.quotepath=false", "-C", REPO_ROOT, "status", "--porcelain"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
    )
    for line in out.stdout.splitlines():
        if not line.startswith("?? "):
            continue
        path = line[3:].strip().strip('"')
        if path.startswith(("math-tutor-os/学习内容/", "math-tutor-os/系统/04_辅导老师/")):
            warn("关键文件尚未纳入 git: " + path)
except Exception:
    pass


# ---- 12. 冷存储：活跃内容不链接归档 --------------------------------------
if os.path.isdir(content_root):
    for base, dirs, files in os.walk(content_root):
        dirs[:] = [d for d in dirs if d not in ("_archive", ".git", "__pycache__")]
        for fn in files:
            if not fn.endswith((".md", ".json", ".yaml", ".yml", ".txt")):
                continue
            fp = os.path.join(base, fn)
            try:
                txt = read_text(fp)
            except (UnicodeDecodeError, OSError):
                continue
            if "_archive/" in txt:
                err(f"活跃学习内容链接了归档目录: {rel(fp)}")

if progress is not None:
    def walk_archive_paths(obj, path=()):
        if isinstance(obj, dict):
            for k, v in obj.items():
                yield from walk_archive_paths(v, path + (k,))
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                yield from walk_archive_paths(v, path + (i,))
        elif isinstance(obj, str) and "_archive/" in obj:
            yield path

    for path in walk_archive_paths(progress):
        if not path or path[0] != "legacy":
            err("progress.json 在 legacy 之外出现归档路径: " + "/".join(map(str, path)))

ignore_path = os.path.join(REPO_ROOT, ".ignore")
if os.path.exists(ignore_path):
    if "_archive/" not in read_text(ignore_path):
        err(".ignore 未包含 _archive/（日常检索会命中归档）")
else:
    warn(".ignore 不存在（建议加入 _archive/）")


# ---- 13. 归档隔离：索引/复习不出现 _archive ------------------------------
for label, path in [
    ("板书索引", p("学习内容", "04_板书", "00_索引.md")),
    ("复习队列", p("系统", "01_学习进度", "复习队列.md")),
]:
    if os.path.exists(path) and "_archive/" in read_text(path):
        err(f"{label} 出现了归档路径（归档必须隔离）: {rel(path)}")


# ---- 14. 结构精简：旧目录不存在、新目录存在 ------------------------------
NEW_SYS = ["01_学习进度", "02_学习习惯", "03_模板", "04_辅导老师", "05_工具"]
NEW_CONTENT = ["01_学习计划", "02_知识图谱", "03_习题", "04_板书", "05_笔记本"]
OLD_SYS = ["05_学习进度", "06_学习习惯", "08_模板", "09_辅导老师", "工具"]
OLD_CONTENT = ["03_概念笔记", "07_学校作业", "04_习题", "10_板书", "11_笔记本"]

for name in NEW_SYS:
    if not os.path.isdir(p("系统", name)):
        err(f"新编号目录缺失: 系统/{name}")
for name in NEW_CONTENT:
    if not os.path.isdir(p("学习内容", name)):
        err(f"新编号目录缺失: 学习内容/{name}")
for name in OLD_SYS:
    if os.path.exists(p("系统", name)):
        err(f"旧编号目录仍存在: 系统/{name}")
for name in OLD_CONTENT:
    if os.path.exists(p("学习内容", name)):
        err(f"旧编号目录仍存在: 学习内容/{name}")


# ---- 15. 活跃文件不出现旧编号路径 ----------------------------------------
OLD_PATH_PATTERNS = [
    "系统/05_学习进度",
    "系统/06_学习习惯",
    "系统/08_模板",
    "系统/09_辅导老师",
    "系统/工具",
    "学习内容/04_习题",
    "学习内容/10_板书",
    "学习内容/11_笔记本",
    "学习内容/03_概念笔记",
    "学习内容/07_学校作业",
    "03_概念笔记",
    "07_学校作业",
    "概念笔记模板",
    "学校作业索引",
    "05_学习进度",
    "06_学习习惯",
    "08_模板",
    "09_辅导老师",
    "04_习题",
    "10_板书",
    "11_笔记本",
]
SCAN_SKIP = {
    "换课执行Prompt.md",
    "math-tutor-os/系统/01_学习进度/系统变更记录.md",
    "math-tutor-os/系统/05_工具/自检.py",
}
SCAN_EXT = (".md", ".py", ".yaml", ".yml", ".json", ".txt")
for base, dirs, files in os.walk(REPO_ROOT):
    dirs[:] = [
        d for d in dirs
        if d not in (".git", "_archive", "node_modules", "__pycache__")
    ]
    for fn in files:
        if not fn.endswith(SCAN_EXT):
            continue
        fp = os.path.join(base, fn)
        relp = os.path.relpath(fp, REPO_ROOT).replace("\\", "/")
        if relp in SCAN_SKIP:
            continue
        try:
            lines = read_text(fp).splitlines()
        except (UnicodeDecodeError, OSError):
            continue
        for i, line in enumerate(lines, 1):
            if "_archive/" in line:
                continue  # 归档内部保持旧结构，允许出现
            for pat in OLD_PATH_PATTERNS:
                if pat in line:
                    err(f"活跃文件出现旧编号路径「{pat}」: {relp}:{i}")
                    break


# ---- 16. AISC5020 第 01–18 课的正式板书 ----
BOARD_SECTIONS = (
    "引入", "直觉", "几何", "公式卡", "完整手算", "独立复现",
    "易错点与重点答疑", "与已学及机器学习的关系", "分层自测",
)


def check_lesson_board(path, lesson, existing_images):
    board = read_text(path)
    name = os.path.basename(path)

    def issue(message):
        err(f"{name}：{message}")

    sections = re.split(r"^## (.+)$", board, flags=re.M)
    if sections[1::2] != [f"{i} {label}" for i, label in enumerate(BOARD_SECTIONS, 1)]:
        issue("九段标题或顺序与板书模板不一致")
        return
    header, _, _, geometry, cards, worked, practice, pitfalls, _, quiz = sections[::2]
    fields = ("会话ID", "日期", "对应课次与材料页码", "对应概念 id", "修订记录")
    for field in fields:
        if not re.search(rf"^- {field}[：:][ \t]*(?:\n[ \t]+- )?\S", header, re.M):
            issue(f"缺少头部字段或内容：{field}")

    images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", geometry)
    if not images or "**看图**" not in geometry:
        issue("几何段缺少配图或看图说明")
    for image_path in images:
        image_path = image_path.strip("<>")
        if not os.path.isfile(os.path.join(os.path.dirname(path), image_path)):
            issue(f"几何配图不存在：{image_path}")
        if (lesson >= 16 and image_path not in existing_images
                and not re.fullmatch(r"[A-Za-z0-9_.-]+\.png", os.path.basename(image_path))):
            issue(f"新课 PNG 请用英文文件名：{image_path}")

    lines = board.splitlines()
    fences = [i for i, line in enumerate(lines) if line.strip() == "$$"]
    if len(fences) % 2:
        issue("独立公式缺少结束定界符")
    for start, end in zip(fences[::2], fences[1::2]):
        if (start and lines[start - 1].strip()) or (end + 1 < len(lines) and lines[end + 1].strip()):
            issue(f"第 {start + 1} 行公式块前后须留空行")

    parts = re.split(r"^### (.+)$", cards, flags=re.M)
    if len(parts) == 1:
        issue("缺少编号公式卡")
    for i, (title, body) in enumerate(zip(parts[1::2], parts[2::2]), 1):
        if not re.fullmatch(rf"4\.{i} .+（[^）]*[A-Za-z][^）]*）", title):
            issue(f"公式卡标题或编号有误：{title}")
        required = ("符号", "意义与场景", "例（生活版）", "背景与题干", "Step 0｜拆公式")
        labels = re.findall(r"^\*\*([^*\n]+)\*\*", body, re.M)
        if not body.lstrip().startswith("$$\n") or labels[:5] != list(required):
            issue(f"4.{i} 核心公式或五行卡字段顺序有误")
        steps = labels[5:-2]
        if (not steps or any(not re.fullmatch(rf"Step {j}(?:[｜ ·].*)?", label)
                             for j, label in enumerate(steps, 1)) or labels[-2:] != ["检查", "解读"]):
            issue(f"4.{i} 生活例须逐步分行，最后列检查与解读")

    if not re.search(r"^\*\*第 1 步\*\*", worked, re.M):
        issue("完整手算缺少分行步骤")
    if not practice.strip() or re.match(r"(?:请|遮住答案，)?(?:去)?做第\s*9\s*节", practice.strip()):
        issue("第 6 节应自带一道换数微复现题")
    before, sep, after = pitfalls.partition("### 重点答疑 / 课件勘误")
    if not 3 <= len(re.findall(r"^(?:[-*]|\d+\.)\s+\S", before, re.M)) <= 5 or not sep or not after.strip():
        issue("第 7 节应同时有 3–5 条考场易错点和重点答疑")
    if re.findall(r"^### (.+)$", quiz, re.M) != ["独立练习", "参考答案（先自己做完再看）"]:
        issue("第 9 节练习与答案标题或顺序有误")
    solutions = quiz.partition("### 参考答案（先自己做完再看）")[2]
    if not re.search(r"(?:§\s*6|第\s*6\s*节).{0,8}(?:微复现|独立复现)", solutions):
        issue("参考答案缺少第 6 节微复现解答")


if progress and (progress.get("course") or {}).get("id") == "AISC5020":
    board_dir = p("学习内容", "04_板书")
    if os.path.isdir(board_dir):
        lessons = []
        existing_images = set()
        for filename in sorted(os.listdir(board_dir)):
            match = re.fullmatch(r"S\d+_第(\d+)课_.+\.md", filename)
            if not match:
                continue
            lesson, path = int(match[1]), os.path.join(board_dir, filename)
            if lesson <= 15:
                existing_images.update(ref.strip("<>") for ref in re.findall(
                    r"!\[[^\]]*\]\(([^)]+)\)", read_text(path)))
            if 1 <= lesson <= 18:
                lessons.append((path, lesson))
        for path, lesson in lessons:
            check_lesson_board(path, lesson, existing_images)


# ---- 输出 -----------------------------------------------------------------
print("=== math-tutor-os 自检（结构精简版）===")
if progress is not None:
    status = (progress.get("course") or {}).get("status", "未声明")
    print(f"课程状态: {status}")
if warns:
    print("\n[警告]")
    for w in warns:
        print("  ! " + w)
if errors:
    print("\n[错误]")
    for e in errors:
        print("  x " + e)
    print(f"\n结果: 失败（{len(errors)} 个错误，{len(warns)} 个警告）")
    sys.exit(1)
print(f"\n结果: 通过（0 个错误，{len(warns)} 个警告）")
