# 09 交互式日报 HTML 规范（v1.6）

> 每日 08:05 定时运行在写完 `日报/YYYY-MM-DD.md` 之后，**必须**同步产出一份单文件可交互 HTML：`日报/YYYY-MM-DD.html`。
> 本文档是给「写 body 片段的人（智能体）」看的施工图；样式与交互脚本已固定，日常只写内容片段。
> v1.5（2026-12-18）：新增「不感兴趣」= 直接剔除（岗位卡 `.ignore-btn` + 筛选条「已忽略」视图 + 空态提示）。旧版 body 不写 `.ignore-btn` 也能通过校验（仅警告，脚本会自动补「已忽略」按钮），但新产出必须写上。
> v1.6（2026-12-24）：岗位卡新增两块详解——**岗位 JD 分析**（`.detail.full.jda`：核心职责 / 必备技能 / 经验要求 / 加分项 / 筛选重点）与**定向简历润色方案**（`.detail.full.rp`：应突出的经历 / 关键词 / 量化成果表达 / 需调整或弱化），与 md 第二节一致。旧版 body 不写这两块只给警告不阻断（`build_report.py` 统计里会显示 `JD分析 0 张 ｜ 简历润色 0 张`），但**新产出必须写上**。

---

## 一、三件套结构

| 文件 | 作用 | 谁会改 |
|---|---|---|
| `求职罗盘/templates/shell.html` | HTML 外壳，占位符 `{{TITLE}} {{DESC}} {{CSS}} {{BODY}} {{JS}}` | 不随日期改动 |
| `求职罗盘/templates/report.css` | 统一样式（含筛选条 / 已投 / 不感兴趣剔除 / 打印 / 响应式） | 不随日期改动 |
| `求职罗盘/templates/report.js` | 交互脚本（评分环无障碍、回到顶部、口令复制、筛选 + 标记已投 + 不感兴趣 localStorage、空态提示） | 不随日期改动 |
| `求职罗盘/templates/bodies/<date>.html` | **当日 body 片段**（只写 `.wrap` 内部内容，不含 `<html>/<head>/<style>/<script>`） | 每天新写 |
| `求职罗盘/build_report.py` | 校验 body → 套壳 → 写出 `日报/<date>.html` → 成品自检 | 不随日期改动 |

**技术红线**：HTML 必须单文件自包含——禁止 `<link rel="stylesheet">`、`<script src=`、`@import`、`url(http…)`；样式/脚本一律内联。

---

## 二、一条命令

```bash
# 生成（校验通过才写文件；退出码 0 = 成功）
python3 求职罗盘/build_report.py --date 2026-12-18

# 只校验不写文件
python3 求职罗盘/build_report.py --date 2026-12-18 --check
```

- 校验失败会列出**全部**错误并退出 1、不写文件 → 按错误改 body 片段后重跑，直到退出码 0。
- 脚本自带成品自检：未替换占位符 / 外链资源 / `</html>` 收尾。
- 路径全部按脚本位置自动定位，在任意目录执行均可。

---

## 三、body 片段必备结构（校验器逐条检查）

### 1. 五个必填区块（id 固定，导航锚点依赖它）

| id | 内容 | 对应 md 日报 |
|---|---|---|
| `id="jobs"` | 岗位推荐区（含筛选条 + 岗位卡） | 第一节 + 第二节详解卡 |
| `id="plan"` | 当日学习计划 | 第三节 |
| `id="todo"` | 今日行动清单 | 第四节 |
| `id="pool"` | 已剔除 / 观察池 / 数据缺口 | 第五节 |
| `id="feedback"` | 投喂与反馈口令（footer） | 第六节 |

片段开头写 `<h1>2026-12-18（周五）</h1>` 之类——生成器会用它自动拼 `<title>` 与 meta description。

### 2. 头部 hero 与漏斗（照抄 2026-12-18 body，只换数字）

- 若当日 `workspace.py --check-update --daily --date <日期>` 输出了 `<div class="update-banner" ...>…</div>` 新版本提示块，原样放在 `<header class="hero">` 之前（无更新时不放；打印时样式自动隐藏）。
- `.hero` 里放标题、日期、一句话结论 chips（如「今日无 P0 · 4 条均为 P1」）、五档权重条、漏斗数字、口径注。
- `.quicknav` 锚点：`#jobs #plan #todo #pool #feedback`。

### 3. 岗位卡（`#jobs` 内）

**筛选条（固定写法，只改「全部 N」的数字与统计文字）**：

```html
<div class="filterbar" id="jobFilter" role="group" aria-label="岗位筛选">
  <button class="filter-btn" type="button" data-filter="all" aria-pressed="true">全部 4</button>
  <button class="filter-btn" type="button" data-filter="todo" aria-pressed="false">未投</button>
  <button class="filter-btn" type="button" data-filter="done" aria-pressed="false">已投</button>
  <button class="filter-btn filter-btn-ign" type="button" data-filter="ignored" aria-pressed="false">已忽略 0</button>
  <span class="filter-stat" id="jobStat">已投 0 条 · 已忽略 0 条 · 共 4 条</span>
</div>
```

**每张岗位卡（每张都必须齐全）**：

```html
<article class="job p0|p1|p2" data-job-id="2026-12-18-01" data-prio="P1">
  …rank / badges / <h3>岗位名</h3> / org…
  <div class="score" style="--s:81;--ring:#b86a09"><b>81</b><span>匹配度</span></div>
  <div class="jobtools"><button class="mark-btn" type="button" aria-pressed="false">标记已投</button><button class="ignore-btn" type="button" aria-pressed="false">不感兴趣</button></div>
  <div class="detail-grid">
    <div class="detail full jd"><div class="dt">📋 JD 要点</div>…</div>
    <div class="detail ev"><div class="dt">✅ 匹配证据</div>…</div>
    <div class="detail gap"><div class="dt">⚠️ 短板 / 要补</div>…</div>
    <!-- v1.6 新增：以下两块放在同一个 .detail-grid 内、.detail.full 独占整行 -->
    <div class="detail full jda">
      <div class="dt">🧩 岗位 JD 分析</div>
      <ul class="kv">
        <li><b>核心职责：</b>…</li>
        <li><b>必备技能：</b>…（JD 没写就写「未写明」）</li>
        <li><b>经验要求：</b>…</li>
        <li><b>加分项：</b>…</li>
        <li><b>筛选重点：</b>…</li>
      </ul>
    </div>
    <div class="detail full rp">
      <div class="dt">🎯 定向简历润色方案</div>
      <ul class="kv">
        <li><b>应突出的经历：</b>…</li>
        <li><b>关键词：</b>关键1 / 关键2 / …</li>
        <li><b>量化成果表达：</b>…（数字只能来自 02 简历档案）</li>
        <li><b>需调整或弱化：</b>…</li>
      </ul>
    </div>
  </div>
  <div class="cta-row">
    <a class="btn btn-go" href="https://真实链接" target="_blank" rel="noopener noreferrer">去投递 →</a>
  </div>
</article>
```

校验项：
- `data-job-id`（全局唯一，建议 `日期-序号`，用于「已投 / 已忽略」记忆）+ `data-prio`（P0/P1/P2）；
- `class="score"` 评分环，`--s:` 为匹配度数字，`--ring:` 按级别取色；
- `class="mark-btn"` 标记已投按钮（**每张卡 1 个**）；
- `class="ignore-btn"` 不感兴趣按钮（**每张卡 1 个**；v1.5 新增，缺失只给警告不阻断，脚本会自动补「已忽略」视图按钮）；
- 至少 1 个 `<a class="btn …" href="https?://…" target="_blank">` 真实投递链接；
- **v1.6 新增**：每张岗位卡各 1 个 `.detail.full.jda`（岗位 JD 分析，内含 5 个 `<li>` 子项：核心职责 / 必备技能 / 经验要求 / 加分项 / 筛选重点）与 `.detail.full.rp`（定向简历润色方案，内含 4 个 `<li>` 子项：应突出的经历 / 关键词 / 量化成果表达 / 需调整或弱化）——**缺失只给警告不阻断**（旧版 body 兼容），但新产出必须写齐；子项数不足 5 / 4 个时也会给警告提醒补全；
- 内容必须与同日 md 日报一致（同一批岗位、同一批分数、同一批详解，不另起一套）。

### 4. 学习任务卡（`#plan` 内，1–3 个）

```html
<div class="plan-grid">
  <div class="plan prio">…</div>   <!-- 首推任务加 prio -->
  <div class="plan">…</div>
</div>
<div class="total-time">合计 135 分钟</div>
```

校验项：`<div class="plan">` 1–3 个（不能超过 3 个）。

### 5. 反馈口令（`#feedback` 内）

至少 1 个 `<span class="slash">口令文字</span>`（点击复制 + toast）。口令须与 md 第六节一致，且都是 `04_反馈日志.md` 已定义的口令形态（`投了 XX` / `对 XX 不感兴趣` / `XX 方向别再推` / `权重调到 N` / `改成每周 3 天也能接受` / `Tn 做完了`）。

---

## 四、降级模式（当日 0 岗 / 部分缺失）

- 当日有效新岗为 0：仍要写出 HTML，在片段根层加 `data-empty="1"`，`#jobs` 内写「今日无新增」说明卡 + 观察池临期提醒，岗位卡可以为 0 张；筛选条可保留（全部 0 / 未投 / 已投 / 已忽略 0）。
- md 日报写了但 HTML 构建失败：**不要把失败藏起来**——回复里注明「交互版生成失败：<原因>」并给出 md 路径；次日运行会重新生成当天的 HTML。

---

## 五、交互能力清单（report.js 提供，写 body 不用管）

| 能力 | 说明 |
|---|---|
| 优先级/已投/已忽略筛选 | 点「全部 / 未投 / 已投 / 已忽略」切换显示；「全部 N」的 N = 总数 − 已忽略（已剔除不计）；`#jobStat` 实时显示「已投 a 条 · 已忽略 b 条 · 共 N 条」 |
| 标记已投 | 点按钮切换，卡片置灰划线；记忆存 `localStorage` 的 `jobcompass:applied:v1`，**跨天累计**；个人浏览器本地生效，不上传 |
| 不感兴趣（直接剔除） | 岗位卡右上「不感兴趣」点一下：该岗位立即从 全部 / 未投 / 已投 视图隐藏（等于剔除出推荐列表），记忆存 `localStorage` 的 `jobcompass:ignored:v1`，跨天累计；点筛选条「已忽略 b」可查看被剔除的岗位，卡片按钮变「↩ 恢复推荐」，点一下恢复。仅本机，不上传、不改台账 |
| 空态提示 | 当前筛选下 0 张卡片时自动显示提示（如「全部 4 条都已被剔除 —— 点『已忽略』可查看并恢复」） |
| 一键复制同步口令 | 筛选条右侧「复制同步口令 (N)」按钮自动把本页已标记的「已投 / 不感兴趣」打包成标准反馈口令（如 `投了 广发证券 行业研究实习生；对 eBay 不感兴趣`），点一下复制后粘贴回对话即可批量同步台账与岗位库 |
| 口令点击复制 | `.slash` 点击或回车即复制 + toast 提示 |
| 回到顶部 | 滚动 >480px 出现右下角 ↑ 按钮 |
| 评分环无障碍 | 自动补 `role="img"` 与 `aria-label="匹配度 81"` |
| 打印友好 | 打印时隐藏筛选条/已投/不感兴趣按钮/空态提示/回到顶部 |
| 响应式 | ≤680px 单列，手机可直接看 |

> 「标记已投」「不感兴趣」都只是你浏览器里的私人清单，**不等于**台账更新；台账状态仍以你在对话里说 `投了 XX` 为准，要让某方向次日不再推，请在对话回 `对 XX 不感兴趣`（见 `04_反馈日志.md`）。
