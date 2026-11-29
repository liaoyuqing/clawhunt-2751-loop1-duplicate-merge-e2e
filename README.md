# 闭环一：重复录入的查重提示与联系人合并（端到端用例 + 接口桩）

会员空间平台「端到端联调与回归测试」阶段的第 7 个工单。交付物是**一套可复跑的端到端用例**：三段页面步骤用 Playwright，数据断言用 pytest + httpx。用例跑在一个**同仓的接口桩**上——它按 S2-CRM / S2-AUDIT 的接口契约实现查重、合并、软删除与审计落库，因此用例断言的每个数字都来自真实的 HTTP 调用、真实的数据库行，而不是预设的 mock 返回值。

所有数据都是虚构的：企业名以「示例」开头，统一社会信用代码以 `91340000MA2XDEMO` 开头，手机号取自未分配的 `138-0000-0000` 至 `138-0000-9999` 号段。仓库内不含任何真实企业、个人信息、客户名称或密钥。

## 目录

| 路径 | 内容 |
| --- | --- |
| `tests/e2e/test_loop1_duplicate_merge.py` | 5 个页面用例：步骤 1 / 2 / 3 各自独立，另有取消路径与列表渲染两个对照 |
| `tests/api/test_duplicate_merge_api.py` | 18 个接口用例：查重三档、合并计数、列表/详情可见性、审计字段与过滤 |
| `tests/fixtures/predata.py` | 前置数据脚本（企业、联系人、互动记录、标签、活动报名），全部虚构 |
| `tests/conftest.py` | 每个用例独立租户、一次性数据库、会话级 Uvicorn、会话级浏览器 |
| `backend/` | 接口桩：FastAPI + SQLAlchemy 2 + Pydantic 2，含一个最小工作台页面 |
| `docs/checks/pytest.log` | 全量 verbose 运行日志 |
| `docs/checks/assertions.json` | 测试运行期间实测出的数字（合并前后计数、状态码等） |
| `docs/screenshots/` | 三步关键界面的截图 |

## 快速开始

    python -m venv .venv && . .venv/bin/activate      # Windows: .venvScriptsactivate
    pip install -r requirements.txt
    python -m playwright install chromium             # 首次运行需要下载浏览器
    python -m pytest -v                               # 期望末行 23 passed

数据库与浏览器都可以用环境变量覆盖：

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./.data/loop1.db` | 测试自己会改写成临时目录的一次性库；手工起服务时才用到默认值 |
| `PLAYWRIGHT_BROWSERS_PATH` | Playwright 默认目录 | 浏览器已装在其它位置时指向它 |

`DATABASE_URL` 支持两种形态，写法与驱动严格对应：

| 形态 | 示例值 | 说明 |
| --- | --- | --- |
| SQLite | `sqlite:///./.data/loop1.db` | 默认，零配置 |
| PostgreSQL | `postgresql+psycopg://用户名:口令@主机:5432/库名` | `+psycopg` 是 psycopg 3 驱动 |

`backend/db.py` 里的 `normalise_url()` 会把裸 `postgresql://` 或 `postgres://` 自动改写成 `postgresql+psycopg://`，因为项目只装 psycopg 3（不是 psycopg2）；其它不认识的 scheme 直接报错，不会带病连库。表结构由 `backend.db.create_all()` 在建库后创建，`python -m backend` 启动时自动执行。

手工把桩跑起来看页面：

    python -m backend                                 # 本机 8000 端口，企业录入页 /crm/companies/new?org_id=org-demo

重新生成证据（会清空并重写 `docs/checks` 与 `docs/screenshots`）：

    python tools/run_checks.py

## 三档查重规则

| 情形 | 判定 | 页面表现 | 接口表现 |
| --- | --- | --- | --- |
| 统一社会信用代码相同 | `blocking` | 红色提示、给出已存在企业链接、无确认按钮、保存按钮禁用 | `GET /api/crm/companies/check` 返回 `level=blocking`；`POST /api/crm/companies` 除非显式 `confirmed_duplicate=true` 否则 `409 duplicate_credit_code` |
| 名称相近（忽略「有限公司」「有限责任公司」「股份有限公司」「公司」后缀与空白）且代码不同 | `suspected` | 黄色提示「疑似重复」，给出链接和「确认保存」按钮 | `level=suspected`，`POST` 直接 `201` |
| 名称与代码都不冲突 | `none` | 不弹窗，直接保存 | `level=none` |

合并规则只有一条：**先查重、后合并，合并必须是显式动作**。手机号重复不会静默覆盖，页面给出候选列表让操作人选保留方。

## 合并做了什么

`POST /api/crm/contacts/merge` 接收 `{keep_id, merge_id}`，在一个事务里：

1. 把被合并方的 `interactions`、`activity_signups` 的外键改到保留方；
2. 把被合并方的 `contact_tags` 搬到保留方，**已经存在的同标签跳过**（否则标签会重复计数）；
3. 给被合并方写 `deleted_at` 与 `merged_into_id`（软删除 + 溯源指针）；
4. 追加**一条** `contact.merge` 审计记录，字段为 `actor_id`、`keep_id`、`merged_id`，`detail` 里记下搬动的条数。

软删除后的行为：列表接口不再返回该联系人；详情接口返回 `410 contact_deleted`，响应体带 `deleted_at` 与 `merged_into_id`——既不是 200 的假活，也不是无信息的 404，调用方能直接跳回保留方。审计接口不受这个软删除影响，`contact.merge` 记录始终可查（平台的审计表按 `is_deleted` 过滤，与业务表的 `deleted_at` 无关）。

## 验收标准对照

| AC | 落点 | 证据 |
| --- | --- | --- |
| 1. 3 个步骤的用例全部通过 | `test_step1_…` / `test_step2_…` / `test_step3_…` 三条独立用例，各自 PASS | `docs/checks/pytest.log` 三行 PASSED |
| 2. 合并后保留方互动记录数等于合并前两者之和 | 保留方 3 条 + 被合并方 2 条 → 5 条；断言用接口回读的时间线长度，并检查被合并方的时间线不再可用 | `assertions.json` 的 `merge_counts_before` / `merge_counts_after` |
| 3. 被合并联系人不在列表、详情返回删除标记 | 列表断言 ID 缺席（同时断言未受影响的联系人仍在，作反向对照）；详情断言 `410` 且带 `merged_into_id` | `list_ids_after_merge`、`merged_detail_status`、`untouched_detail_status` |
| 4. 审计接口能查到 merge 记录且三字段齐全 | 按 `action=contact.merge` 查询，断言 `actor_id`、`keep_id`、`merged_id` 与合并返回一致；再按两个 ID 各查一次 | `merge_audit_rows_added`、`audit_filter_hits` |

## 对接点（S2-CRM / S2-AUDIT 落地后替换什么）

本单依赖 S2-CRM 与 S2-AUDIT，二者尚未交付，所以仓内是**同契约的桩**。接真实服务时只改 `tests/conftest.py` 里的 `base_url` fixture 与 `tests/fixtures/predata.py` 的造数入口，用例正文不用动。

桩实现的接口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/crm/companies/check?credit_code=&name=` | 查重，返回 `level` / `matches` / `message` |
| POST | `/api/crm/companies` | 新建企业，重复代码返回 409 |
| GET | `/api/crm/companies` | 租户内企业列表（用于证明「没有保存」） |
| GET | `/api/crm/contacts` | 联系人列表，默认不含已合并 |
| GET | `/api/crm/contacts/duplicates?phone=` | 同号候选 |
| GET | `/api/crm/contacts/{id}` | 详情，已合并返回 410 |
| GET | `/api/crm/contacts/{id}/timeline` | 互动 / 报名 / 标签，合并计数的来源 |
| POST | `/api/crm/contacts/merge` | 执行合并 |
| GET | `/api/audit/logs?action=&keep_id=&merged_id=` | 审计查询 |

真实 S2-CRM 若把「查重」做成 `POST /api/crm/companies/check` 或把合并做成异步任务，只需在 `predata.py` 里换成对应调用，断言本身（计数求和、列表缺席、审计三字段）不变。

## 测试结果

最近一次全量运行：`23 passed`，EXIT=0，日志见 `docs/checks/pytest.log`。其中页面用例 5 条（三步 + 取消路径 + 列表渲染），接口用例 18 条。截图见 `docs/screenshots/`。

## 已知边界

* 前置数据里的互动记录、标签、活动报名目前没有录入界面，所以由 `tests/fixtures/predata.py` 直接在服务层写入；企业的查重与保存走完整页面交互。
* 接口桩用 SQLite 跑测试；生产是 PostgreSQL 16，桩里的模型没有用到 PG 专有类型，切换只需改 `DATABASE_URL`。
* 该工单不涉及权限模型，桩里操作人固定为 `user-sales-1`（虚构账号），真实落地时从请求上下文取。