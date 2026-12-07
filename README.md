# 钟表游丝校准台 · cc-watchhair-lab

其他垂类 · 钟表游丝校准台（从零新建，禁同皮换骨）。

- 端口：**14300**
- 栈：tornado
- 导航壳：timeline / 主题 gunmetal
- 主链：机芯入台 → 游丝选配 → 摆轮装校 → 等时性测 → 位差测 → 温度补偿 → 走时走字 → 出厂检定签
- 登录：`dispatcher` / `watchhair`；`observer` / `watchhair`
- 禁同骨：切向/粗磨/克拉/品位证/回测批/风控尺
- 15 切口：`题库/watchhair_15切口规划_20261204.md`

## 出厂检定签 · 溯源/有效期/签章

签发必须把**标准器溯源号**与**有效期窗**（valid_from/valid_to）和签章捆在一起；缺任一侧，签章不得进入正式。

- 残签（细则）：列表可见 `残签` 与缺侧、不算正式签；详情（`GET /api/certs/{id}/detail`）点出缺侧；联读核验只读已齐套正式签。
- 命运案当班择定（会改下游读集合）：
  - **甲案** `POST /api/certs/issue`：缺溯源或缺有效期整笔撤回（账册不落项、正式集合零增）。
  - **乙案** `POST /api/certs/intent` → `materialize` → `promote`：意图先沉 `issue_ledger`，物化包 `已齐套` 冻结，升正后核验改读 `正式`，残签经 `POST /api/certs/archive` 沉入只读 `cert_archive`。禁止先亮签章再补溯源。
- 走字链路：`GET /api/rates/verify-candidates` 只返回正式签；残签/冻结/已齐套未升正一律不列。
- 并发：`BEGIN IMMEDIATE` 串行化，同走字两端抢签只一路落库（账册/物化唯一索引兜底）。

```powershell
python -m pytest tests/test_wh_trace_alpha.py tests/test_wh_trace_beta.py tests/test_wh_trace_race.py
python scripts/race_trace_validity.py --threads 8
```

```powershell
cd claude-workspace/scripts
python _smoke_lab_access.py --dir ..\cc-watchhair-lab --keep-up
```
