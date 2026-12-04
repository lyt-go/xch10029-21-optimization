# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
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
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 覆盖筛选与演练补招工作台

针对“科普宣传受众换批次后补招名单重复”和疏散演练补招跨车次重复通知问题，
在通用模块之外新增了活动作用域的覆盖筛选引擎与办理工作台：

- 后端：`backend/app/services/coverage.py`（领域规则与办理事务）、
  `backend/app/routers/coverage.py`（`/api/coverage/*` 接口）、
  `backend/app/coverage_seed.py`（鲁甸 HP-25003 演练 + 科普 PE-2 共用受众的场景数据，
  持久化在 `coverage_workspace` 表，随 SQLite 保存，重开名单不丢用法与冲突处理记录）。
- 前端：`frontend/src/components/CoverageWorkbench.vue`，挂在
  `/evacuation_drill`（演练工作台内嵌完整车次流程）、`/public_education`（科普批次去重视图）
  和独立路由 `/coverage`（导航“覆盖补招工作台”）。

覆盖筛选硬规则：

1. 身份键为「原活动引用 + 受众编号 + 实际接收对象」，同名群体（鲁甸/宝兴两名“王梓涵”、
   两个六年级(2)班）按原活动区分，不按姓名合并；
2. 跨隐患点签到（CV-102、CV-118 @ HP-25001）不抵扣 HP-25003 演练覆盖；
3. 同一次覆盖内重复实际签到（CV-625/CV-626）只计一次；
4. 补招对象以经核对的演练补招范围单 `SCOPE-DRILL-20261205` 为权威依据，
   学校 3 名从未参训者（原候补号 `HB-LTZX-L62-01/02/03`）与居民 2 名从未签到者
   （`HB-BBC-JM-01/02`）均可逐人检出；
5. 正式通知（如 `NTF-DRILL-20261203-001/002`）为不可变台账，可回查原补招人与依据；
   CV-630 晚到补签到（郑安平，AU-R-003）判定已覆盖，第一车、第二车均不发通知，
   晚到签到不改旧通知；
6. 通知发送幂等：同一范围条目/同一受众同一活动已有正式通知即跳过；
   若今车已发同批一人，其余人员原候补号转下班并留痕，不得计为本车已收。

办理流程（接口与界面按钮一致）：

```text
GET  /api/coverage/state                 工作台完整快照（范围单/筛选/车次/通知/事件流）
GET  /api/coverage/filter?activity=evacuation_drill:3   优化后覆盖筛选结果
POST /api/coverage/buses/BUS-1/confirm 确认本车（真实收到学校人员 vs 余席保留其他用途）
POST /api/coverage/buses/BUS-2/notify    第二车按条目办理同一批真实通知（幂等+冲突拦截）
POST /api/coverage/buses/BUS-2/verify    核验后车实际接收人数与每人原编号
GET  /api/coverage/notifications/{no}    单条通知回查原补招人与依据
POST /api/coverage/checkins               登记签到/补签到（冲突只记录不改旧通知）
```

场景默认终态：第一车确认结论为 `seat_reserved_other_use`（余 1 席由
`HOLD-BUS1-01` 保留给现场工作组，居民已发 2 席保留）；学校三人同班在第二车
（带队老师杨晓梅，容量 3）整组办理，第二车实收 3 名且每人原编号可回查；
科普 PE-2 换批次 12 条原始名单去重为 11 名受众、剔除 1 条跨批次重复。

端到端验收脚本（标准库，可重复运行、幂等）：

```bash
python3 scripts/verify_coverage.py http://127.0.0.1:8000
```

