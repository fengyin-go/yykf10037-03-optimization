# 应急救灾协同台

指挥部、救援队和物资中心协同管理灾害事件、调度救援队伍、调配应急物资、跟踪人员搜救并记录灾后损失与恢复进展。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 灾害事件 | `disaster_event` | 灾害 | 灾害名称、灾害类型、发生地点 |
| 队伍调度 | `team_deploy` | 调度单 | 队伍名称、出动人数、装备清单 |
| 物资调配 | `material_alloc` | 调配单 | 物资名称、调配数量、来源站点 |
| 搜救跟踪 | `search_rescue` | 搜救记录 | 搜救区域、搜救对象、搜救状态 |
| 物资储备 | `supply_station` | 储备站 | 站点名称、站点位置、物资品类 |
| 医疗救治 | `first_aid` | 救治记录 | 伤者姓名、伤情类别、救治措施 |
| 通信保障 | `comm_tower` | 通信站 | 站点位置、覆盖范围、设备类型 |
| 灾民安置 | `affiliate` | 安置记录 | 安置点名称、容纳人数、已安置人数 |
| 损失评估 | `damage` | 损失单 | 评估区域、评估对象、损失类型 |
| 恢复重建 | `restore` | 重建方案 | 方案编号、重建区域、重建内容 |
| 志愿者调配 | `volunteer` | 志愿者 | 姓名、特长、调配岗位 |
| 预警发布 | `warning` | 预警 | 预警编号、预警类型、发布范围 |
| 区域巡逻 | `patrol` | 巡逻记录 | 巡逻区域、巡逻人员、巡逻时间 |
| 社会捐赠 | `donation` | 捐赠记录 | 捐赠方、捐赠内容、评估价值 |
| 避难场所 | `shelter` | 场所 | 场所名称、场所类型、容纳人数 |
| 交通调度 | `transport` | 交通单 | 车辆编号、车辆类型、出发地点 |
| 善后工作 | `aftermath` | 善后记录 | 涉及家庭、善后事项、处理进展 |
| 演练管理 | `training` | 演练记录 | 演练主题、参演单位、演练日期 |
| 技术支撑 | `tech_support` | 支撑记录 | 技术类型、支撑事项、投入设备 |
| 对外联络 | `liaison` | 联络记录 | 联络对象、联络事项、联络方式 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 每个模块仍保留独立`backend/app/services/<模块>.py`；纯前端保留
  `frontend/src/domain/<模块>.ts`，用于承载业务逻辑。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 物资盘点交割单（supply_station × material_alloc 协同）

物资储备页的「物资盘点」不再把站点打回草稿，而是登记成独立的**盘点交割单**，
把盘点数量与同一储备站的调配签收对齐，形成值班员可核对、可追溯的交割依据。
相关领域逻辑在 `backend/app/services/stocktake.py`，路由在
`backend/app/routers/stocktake.py`（前缀 `/api/stocktake`）。

### 两张内部表（不进入 20 个业务模块的导航与概览）

| 内部表 | 含义 | 关键约束 |
| --- | --- | --- |
| `stocktake` | 盘点交割单 | 开盘盘点数量不可变；同站同物资同时只允许一份未确认单 |
| `stock_receipt` | 签收台账 | 按 `material_alloc_id` 幂等，重复提交只累加 `submit_count` |

### 签收的两类归属

- **开盘时已办结**：开盘那一刻已签收的调配单，盘点数量已不含这些货，只核对、不扣减。
- **结盘期间办成**：开盘后、结盘前到达的签收（含车组迟到、下一班补传），
  盘点时货仍在站，签收后才离站，计入扣减。
- 确认可用量 = 盘点数量 − 结盘期间办成签收合计，是一份完整数字；
  盘点未确认期间，调配审批只沿用上一份完整依据（最近交割单或账面现存数量），
  未确认盘点读数只提示、绝不与上一轮总量拼成承诺。
- 同一调配单的签收重复提交只记一次，原条目的班组、归属交割单与阶段不会被另一班覆盖。
- 结盘后把确认可用量与依据（如「盘点100 - 结盘期签收22 = 可用78」）回写储备站，
  并在审批通过的调配单上留存 `审批依据` / `审批依据交割单` / `审批时可用量`。

### 主要接口

| 方法与路径 | 作用 |
| --- | --- |
| `POST /api/stocktake/sheets/open` | 登记盘点数量并开盘（读数冻结） |
| `POST /api/stocktake/sheets/{id}/close` | 结盘确认，算出确认可用量并回写仓储页 |
| `GET  /api/stocktake/sheets` / `/{id}` | 交割单列表 / 详情（含两类签收与回执次数） |
| `POST /api/stocktake/receipts` | 登记签收回执（幂等） |
| `GET  /api/stocktake/receipts` | 签收台账，可按调配单反查归属哪次盘点 |
| `GET  /api/stocktake/availability` | 审批读取的唯一完整可用量依据 |

前端在物资储备页提供「盘点交割单」面板与交割单/签收抽屉，在物资调配页提供
「调配审批可用量依据」面板；动作请求会带上当前班组与值班员（`operator`/`crew`），
刷新后由 `localStorage` 保留值班上下文。

