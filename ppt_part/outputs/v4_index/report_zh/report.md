# Lane Crawford Brand Momentum Index: Final Report (Chinese Version)

2026-11-30 · SAM

## Research Purpose

连卡佛的买手决定主推、促销、补货哪些家居品牌时，主要靠滞后的销售数据和经验。本项目的目的是：**用公开的外部信号（Google Trends、Instagram），给连卡佛 30 个 Home & Lifestyle 品牌做一个 Brand Momentum Index，告诉买手哪些品牌正在升温、哪些在降温，以及接下来可能怎么变。**

## Two Angles of Analysis

| 角度 | 问题 | 方法 | 结果见 |
|---|---|---|---|
| ① 现在 | 哪些品牌正在升温、哪些在降温？ | PCA 把 Google Trends 和 Instagram 的 8 个信号合成一个热度指数（brief 指定方法），给出 green/red 预警 | Result 1 |
| ② 未来 | 接下来 8 周哪些品牌会涨、哪些会跌？ | 预测模型给 30 个品牌排名。先比较几个模型，选出最可靠的 Chronos-2，再用它出名单 | Result 2 |

注意：比较模型不是项目目的，只是为了给角度 ② 选一个最可靠的预测工具。选定 Chronos-2 之后，后面所有预测结果都基于它。

## Key Findings

1. **现在**：截至 2026-11-22，综合 Google Trends 和 Instagram，BORGO DELLE TOVAGLIE 和 CASE 正在升温（两者都是低置信度）；BANG & OLUFSEN、HOUSE OF CAPRICORN、TITTOT、KRUG、MEPRA、LANGE PRODUCTION 正在降温。30 个品牌里有 21 个低于自己的平时水平。Google Trends 和 Instagram 几乎不相关（0.05），所以两类数据合在一起看更全面。
2. **未来**：Chronos-2 能比较可靠地排出"谁会涨、谁会跌"。测试期里，它选的"最可能涨的 5 个"实际 -3%，"最可能跌的 5 个"实际 -19%，同期 30 个品牌平均 -6%；25 周里有 19 周"会涨组"好于"会跌组"。但具体涨跌百分比猜不准，所以名单只看排名。接下来 8 周：Jellycat、Vaisselle、Society Limonta 预计上升；Bang & Olufsen、Lange Production、Catellani & Smith、Les Pas Petits、Mepra 预计下降。

## Data

| 数据 | 内容 | 时间范围 | 规模 | 用途 |
|---|---|---|---|---|
| 连卡佛 Home & Lifestyle 品牌目录 | 品牌名和链接 | 2026-11-22 抓取一次 | 415 个品牌 | 抽取 30 个品牌（JELLYCAT、STANLEY 必选，其余随机） |
| Google Trends（global、weekly） | 每个品牌每周的 search interest（各自 0–100） | 2023-11-05 至 2026-11-22，共 160 周（约 3 年） | 30 个品牌 | 热度指数、预测目标、模型输入 |
| Instagram 品牌官方帖子 | 发帖时间、likes、comments | 2023-11 至 2026-11 | 30 个品牌、约 12,000 条 | 热度指数的 Instagram 部分（Result 1） |

**Data Split (time period used for each purpose)**

| 用途 | 时间段 | 长度 |
|---|---|---|
| Training set（训练 / 拟合模型和 PCA 权重） | 2023-11-05 至 2026-04-12 | 前 128 周（80%） |
| Test set（80/20 检验） | 2026-04-19 至 2026-11-22 | 后 32 周（20%）；8 周预测可检验 25 个预测周 |
| 一年检查（52-week holdout，TA 建议） | 用到 2025-11-23 的数据训练，预测之后的一整年 | 训练 108 周，测试 52 周 |
| 现在的热度指数（Result 1） | 2026-11-22 这周，对比 4 周前（2026-10-25） | — |
| 未来名单（Result 2） | 从 2026-11-22 往后预测 8 周（到 2027-01-17） | 8 周 |

**Data Issues and Fixes**

1. **跨品牌校准失败**：原项目把所有品牌换算到同一尺度，结果有的品牌变成全 0。改用每个品牌自己的原始数据、只看相对变化，30 个品牌全部可用。
2. **6 个品牌隐藏了 likes**：BANG & OLUFSEN、KRUG、MAISON DEUX、SOPHIE LOU JACOBSEN、SUITE702、VAISSELLE 在 Instagram 上大部分帖子看不到点赞数。这 6 个品牌的互动量只用 comments 算。因为每个品牌只和自己的过去比，这不影响升降判断。
3. **帖子少或数据稀疏**：CORSI DESIGN（45 条，8 月后没再发帖）、KRUG、HOUSE OF CAPRICORN、MEPRA 帖子较少；BORGO DELLE TOVAGLIE、SUITE702、SOPHIE LOU JACOBSEN 很多周 Google Trends 值为 0；CASE、JURA、USM、STANLEY、KRUG 的名字有其他含义，搜索数据会混入无关内容。这些品牌都标为低置信度。
4. **图片特征没有使用**：团队抓取的图片特征只覆盖 15 个品牌（Instagram 图片链接会过期）。图片描述的是"发了什么内容"，不是"有多热"，所以热度指数只用发帖和互动数据。
5. **最后一周可能不完整**：2026-11-22 这周可能是抓取时还没结束，受它影响的判断要等下次更新后再确认。

## Methodology

### 1. Forecast Target

对每个品牌、每一周，预测**未来 8 周的 Google Trends 平均值，比过去 8 周高了或低了多少（%）**。例如过去 8 周平均 20，未来 8 周平均 25，就是 +25%。

- 用相对变化，是因为 Google Trends 给每个品牌的数是各自的 0–100 比例，STANLEY 的 50 和 MEPRA 的 50 不能比；但"涨了 25%"对哪个品牌都一样，可以排名。
- 为什么是 8 周：大约两个月，适合安排陈列和补货。我们也做了 4 周和 12 周，用来检查结论稳不稳定；结论一致，所以后面主要报 8 周。
- 最后用的是**排名**：哪些品牌比其他品牌更可能涨。

### 2. Baselines

课程要求必须有 baseline。Baseline 是不用训练、一句话就能说清的猜法，我们的模型必须比它好才有价值。用了两个：

| Baseline | 规则 | 例：STANLEY 未来 8 周 |
|---|---|---|
| MomentumContinuation（延续走势，主要对照） | 最近 8 周怎么变，接下来就怎么变。代表买手直觉"最近火的会继续火" | -17%（最近 8 周跌了 17%） |
| SeasonalNaive（照搬去年） | 去年同一段时间怎么变，今年就怎么变 | +3%（去年同期涨了 3%） |

Chronos-2 **不是** baseline，是我们最终选用的模型。"ZeroChange（假设不变）"给所有品牌都猜 0%，没法排名，只在比较预测误差时用作参照。

### 3. Models

只用 project 要求或提到的关键方法：

| 模型 | 为什么用 | 做什么 |
|---|---|---|
| PCA 热度指数 | brief 指定 | 把 4 个 Google Trends 信号和 4 个 Instagram 信号合成一个热度分（Result 1）；也拿 Google Trends 部分试了预测未来 |
| SARIMAX | brief 指定（经典时间序列） | 每个品牌单独拟合自己的走势 |
| Prophet | brief 指定（经典时间序列） | 每个品牌单独拟合趋势 + 年度季节性 |
| LSTM | Deep learning（TA 提到） | 神经网络，用 30 个品牌一起训练 |
| **Chronos-2** | **Pre-trained deep learning（TA 要求用预训练模型）** | **Amazon 2025 年 10 月发布的预训练时间序列模型。不用我们的数据训练，直接用每个品牌的历史预测。发布在测试期之前，不可能见过测试数据** |

另外也试过 Ridge、GradientBoosting 等普通机器学习模型，结果都不如 Chronos-2，记录在代码输出里，这里不展开。预测只用 Google Trends 数据；Instagram 数据用在热度指数里（Result 1）。

### 4. Evaluation Metrics

测试期的每一周，模型把 30 个品牌从"最可能涨"排到"最可能跌"；8 周后真实数据出来，再按真实涨跌排一次，比较两个排名：

- **Spearman（主指标）**：两个排名有多像。1 = 完全一样，0 = 和瞎猜一样，负数 = 排反了。
- **Precision@5**：模型选的前 5 名里，有几个真的是涨得最多的前 5 名。0.4 = 平均抓中 2 个。
- **Direction accuracy**：涨跌方向猜对的比例。
- **是不是运气（significance）**：用 bootstrap 把测试周反复重抽几千次，得到 95% 置信区间。整个区间都大于 0，才算"可靠地比 baseline 好"。

PCA 不是评价指标，而是做热度指数的方法，在 Result 1 里解释。

## Result 1: Which Brands Are Gaining or Losing Momentum Now (Brand Momentum Index: Google Trends + Instagram)

这是 brief 要求的"早期预警"：按**当前**热度给品牌排名，并和 4 周前比较。

### How the Index Is Built

热度指数把两类数据合在一起：Google Trends 代表**消费者的关注度**，Instagram 代表**品牌在社媒上的热度**（发帖和互动）。每类用 4 个信号，每个信号都只和这个品牌自己的过去比：

| 数据 | Signal | 意思 | 权重（loading） |
|---|---|---|---|
| Google Trends | 4-week momentum | 最近 4 周 Google Trends 平均值，比再前面 4 周高或低多少（短期势头） | 0.34 |
| Google Trends | 8-week momentum | 最近 8 周 vs 再前面 8 周（中期势头） | 0.50 |
| Google Trends | 12-week momentum | 最近 12 周 vs 再前面 12 周（较长期势头） | 0.49 |
| Google Trends | Level z-score | 最近 4 周 Google Trends 值，和品牌自己过去 52 周的平均比高多少（现在是不是在高位） | 0.63 |
| Instagram | 4-week engagement momentum | 最近 4 周的互动量（likes + 2×comments；隐藏 likes 的品牌只用 comments），比再前面 4 周高或低多少 | 0.37 |
| Instagram | 8-week engagement momentum | 同上，用 8 周 | 0.54 |
| Instagram | 8-week posting momentum | 最近 8 周的发帖数，比再前面 8 周多或少多少 | 0.46 |
| Instagram | Engagement level z-score | 最近 4 周互动量，和品牌自己过去 52 周的平均比高多少 | 0.60 |

**Combining the Signals (Two-Step PCA)**

- **第一步**：在每类数据内部各做一次 PCA，得到一个 **Google Trends 分**和一个 **Instagram 分**。同一类的 4 个信号往往一起涨、一起跌，PCA 自动算出一组权重把它们合成一个分，就像把几门课合成总分，但权重由数据算出来。Google Trends 分保留了 4 个 Google Trends 信号 47% 的信息，Instagram 分保留了 4 个 Instagram 信号 51% 的信息。所有权重都是正的，所以分数越高 = 越热。
- **第二步**：两个分数等权相加，得到最终的热度指数。为什么不把 8 个信号直接放进一次 PCA？因为 Google Trends 和 Instagram 几乎不相关（相关系数 0.05），一次 PCA 得到的第一主成分几乎只剩 Instagram，Google Trends 会被忽略。分两步可以让两类数据各占一半。
- 现在 30 个品牌都有 Instagram 数据，所以每个品牌的热度指数都同时用两类数据。
- 权重只用 training set（到 2026-04-12）的数据算。分数换算成 T-score：50 = 普通的一周，每 10 分 = 1 个标准差。
- **Green（升温）**：现在 ≥ 55 分，而且比 4 周前高 5 分以上。**Red（降温）**：现在 ≤ 45 分，而且比 4 周前低 5 分以上。

### Figure 1: Brands Gaining or Losing Momentum

![](fig1.png)

*数据：outputs/v4_index/dashboard/brand_momentum_current.csv · 30 个品牌（全部有 Instagram）· 2026-11-22 这周 vs 2026-10-25 · 预测列来自 Chronos-2*

**怎么看：** 每行一个品牌，按现在的热度指数从高到低排。空心点是 4 周前的分数，实心点是现在的分数，连线表示变化。中间灰色带（45–55）是"普通的一周"。绿色 = 升温，红色 = 降温，* = 低置信度。右边三列：Google Trends 和 Instagram 是两个分数各自的值（绿色 ≥ 55，红色 ≤ 45），用来看是哪类数据在推动；最后一列是 Chronos-2 对未来 8 周的判断（Result 2）。

**重点：**

1. **升温**：BORGO DELLE TOVAGLIE（34→67）主要是 Google Trends 推动（Google Trends 分 69），但它很多周搜索值为 0，属于低置信度。CASE（41→64）主要是 Instagram 推动：Instagram 分 87，Google Trends 分只有 34，说明品牌最近在 Instagram 上的互动明显增加，但搜索还没跟上，可以作为提前信号继续观察；不过 "case" 是常用英文单词，搜索数据混杂，也是低置信度。
2. **降温**：BANG & OLUFSEN（51→30，Google Trends 分只有 24）、HOUSE OF CAPRICORN（53→36）、TITTOT（55→43）、KRUG（51→40）、MEPRA（51→43）、LANGE PRODUCTION（31→24，Google Trends 分只有 12）。其中 HOUSE OF CAPRICORN、KRUG、MEPRA 帖子较少，是低置信度。
3. **Google Trends 和 Instagram 经常不一致**：JELLYCAT 的 Google Trends 分 59（送礼季前在升），但 Instagram 分只有 40，综合 50；HAVILAND 正好相反，Instagram 63、Google Trends 只有 31。两类数据反映的是不同的东西（消费者关注 vs 品牌社媒热度），所以合在一起看比只看一类更全面。
4. **整体**：30 个品牌里 21 个低于 50 分，11 月底大部分品牌的热度低于它们自己的平时水平。
5. **现在 ≠ 未来**：这个指数描述的是现在，用它来预测未来 8 周的排名几乎没用（相关约 0.00）。所以预测未来要另外用模型（Result 2）。两者可以不一致：例如 CASE 现在是 green，模型却把它排在中间。

## Result 2: Which Brands Will Rise or Fall in the Next 8 Weeks (Chronos-2)

先说清楚一个容易误会的点：**8 周预测里，不准的是"具体涨跌百分之几"，准的是"谁比谁更可能涨"（排名）**。所以我们只用排名出名单，不给预测百分比。

### Step 1: Model Selection (Why Chronos-2)

![](fig2.png)

*数据：outputs/v4_models/h8 和 h4_h12 的 bootstrap_tests.csv · 30 个品牌 · 80/20 检验：2026 年 4–11 月；一年检查：2025 年 11 月–2026 年 11 月*

**Figure 2 怎么看：** 每一行是一个模型，分 4/8/12 周三组。左边是 80/20 检验，右边是一年检查。点的位置 = 这个模型的排名得分（Spearman）比"延续走势"baseline 高多少，在 0 线右边就是更好。横线是 95% 置信区间；实心点 = 可靠，空心点 = 可能是运气。蓝色是 Chronos-2。

**Table 1: 8-Week Forecast, 80/20 Test (25 test weeks × 30 brands)**

| 模型 | Spearman | Precision@5 | Direction accuracy |
|---|---|---|---|
| **Chronos-2** | **0.272** | 0.232 | **67%** |
| LSTM | 0.196 | 0.200 | 62% |
| SARIMAX | 0.152 | 0.152 | 63% |
| PCA 指数（Google Trends 信号，直接用来预测） | 0.101 | 0.320 | 47% |
| Prophet | 0.063 | 0.248 | 60% |
| Baseline：照搬去年 | 0.019 | 0.264 | 52% |
| Baseline：延续走势 | -0.117 | 0.152 | 46% |

**重点：**

1. **Chronos-2 最好**：在 3 个预测期 × 2 种检验里，排名得分都是最高的，比 baseline 的提升也都最大，而且 6 次都可靠（置信区间整个大于 0）。8 周一年检查里它的 Spearman 是 0.368。它在训练期的验证集上也最好（0.51），是在看测试结果之前选出来的。SARIMAX 也 6 次都可靠地赢了 baseline，但每次提升都比 Chronos-2 小。
2. **Chronos-2 不是每个指标都第一**：80/20 检验 8 周的 Precision@5 是 0.23，低于 PCA 指数的 0.32。所以它擅长的是"整体排序"，不保证前 5 名都抓准。
3. **延续走势 baseline 是负的**："最近火的会继续火"这个直觉是错的。这些品牌涨多了往往会回落（mean reversion）。Chronos-2 从每个品牌最近几周的水平和季节规律出发，而不是简单延长趋势，所以更准。
4. **具体百分比不准**：如果只比"猜的涨跌幅度差多少"，所有模型都没有比"假设完全不变"更准。这就是名单只用排名的原因。

### Step 2: Does the Chronos-2 Ranking Work in the Test Period?

![](fig3.png)

*数据：outputs/v4_models/h8/predictions_8020_h8.csv · Chronos-2 vs 延续走势 baseline · 25 个预测周，2026-04-12 至 2026-09-27*

**Figure 3 怎么看：** 测试期（2026 年 4–9 月）的每一周，都让模型选出"最可能涨的 5 个品牌"和"最可能跌的 5 个品牌"，再看它们之后 8 周实际怎么变。柱子 = 25 周的典型实际变化；虚线 = 同期 30 个品牌的平均（-6.3%，这段时间整体在跌）。

**重点：**

1. Chronos-2 选的"会涨的 5 个"实际 **-3%**，比整体（-6%）好；"会跌的 5 个"实际 **-19%**，跌得最多。两组相差约 16 个百分点。
2. Baseline 正好反过来：它选的"会涨的"实际跌了 17%，"会跌的"只跌了 2%。
3. 25 周里有 19 周，Chronos-2 的"会涨组"表现好于"会跌组"；baseline 只有 5 周。所以 Chronos-2 的排名对买手有参考价值。

### Step 3: 8-Week Watchlist (from 2026-11-22)

规则：Chronos-2 给 30 个品牌排名，前 6 名标 green（预计上升），后 6 名标 red（预计下降）。

| 排名 | 品牌 | 预警 | 最近 8 周实际变化 | 去年同期变化 | 解读 |
|---|---|---|---|---|---|
| 1 | Borgo delle Tovaglie | Green，低置信度 | +38% | +104% | 很多周搜索为 0，数据太少 |
| 2 | Society Limonta | Green | -38% | -26% | 最近大跌，模型预计反弹 |
| 3 | Jellycat | Green | +23% | +24% | 送礼季前 Google Trends 在涨，和去年一样；但 Instagram 互动偏弱 |
| 4 | Vaisselle | Green | +9% | +4% | 稳步上升，热度指数 4 周涨了 10 分 |
| 5 | Herman Miller | Green，很弱 | -19% | +33% | 只是排名靠前，当作持平 |
| 6 | Stanley | Green，低置信度 | -17% | +3% | 名字有歧义 |
| 25 | Mepra | Red，低置信度 | -36% | +4% | 热度指数也是 red；帖子较少 |
| 26 | Bang & Olufsen | Red | -61% | +7% | 已经很低，还在跌；热度指数也是 red |
| 27 | Catellani & Smith | Red | -9% | +27% | 热度指数滑到普通水平以下 |
| 28 | Les Pas Petits | Red | +16% | -1% | 从秋季高点回落 |
| 29 | Lange Production | Red | -77% | -14% | 热度已接近 0 |
| 30 | Sophie Lou Jacobsen | Red，低置信度 | +26% | +511% | 搜索数据稀疏，波动大 |

**重点：** 最可信的 green 是 Jellycat 和 Vaisselle：都是正常置信度，Google Trends 最近在涨，模型也预计继续上升。Society Limonta 是模型预计的反弹，需要用销售数据确认。最可信的 red 是 Bang & Olufsen 和 Lange Production（现在在降温，Google Trends 大跌，模型也预计继续跌）。这些都是关注度的信号，是提醒买手去核对，不是销售预测。完整 30 个品牌的排名在 `outputs/v4_models/h8/watchlist_8w.csv`。

## Limitations

1. **测试期短**：80/20 检验的 8 周预测只有 25 个预测周，结论的置信区间比较宽。
2. **Google Trends ≠ 销售**：Google Trends 只代表消费者关注度，而且是全球范围、按固定品牌名统计的；名字有歧义的品牌（Case、Jura、USM、Stanley、Krug）会混入无关搜索。
3. **具体涨跌幅度猜不准**：名单只能用排名。
4. **社媒信号有限**：只有品牌官方账号的发帖和互动，反映的是品牌自己的社媒热度，不是消费者在讨论什么；收藏、分享等拿不到。6 个品牌隐藏了 likes，只能用 comments；Corsi Design、Krug、House of Capricorn、Mepra 帖子较少。图片特征只覆盖 15 个品牌，没有使用。
5. **最后一周可能不完整**：Chronos-2 很看重最近几周，受影响的名单判断要等下次更新数据后再确认。
