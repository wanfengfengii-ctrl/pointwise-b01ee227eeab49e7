# 青禾听辨晚课

教员从手写课卡定版并开轮。学员查看题面，两桌助教各自出示获准的提示。教员收齐牌的结局后揭晓，并封存实际出示记录供下次讲评。

## 启动课堂

使用 Python 3.11 标准库。在工程根目录的三个终端执行。`./classroom-data` 可改为本机专用的数据目录。

```sh
python3 -B -m lesson.http teacher --data-dir ./classroom-data --sample
python3 -B -m lesson.http a --data-dir ./classroom-data
python3 -B -m lesson.http b --data-dir ./classroom-data
```

打开 `http://127.0.0.1:8760/` 操作教员台。甲桌为 `http://127.0.0.1:8761/desk`，乙桌为 `http://127.0.0.1:8762/desk`。三个进程应使用相同的 `--teacher-port`、`--a-port`、`--b-port` 配置。服务仅监听本机回环地址，适用于受信任的课堂工作站。每个角色保存各自的 SQLite 文件。再次启动或装样保留用户定版和已有课堂，重复装样打印原样例版号。

1. 用样例版号开轮，或先在教员页定版。每行选项使用 `标识|名称`，每行提示使用 `标识|提示名称|候选标识,候选标识`。题版编辑链接会以同一个题稿键预填原内容，每次成功提交生成独立题版。
2. 开轮后从教员页进入学员页，并在发牌表单给甲勾选 `ab` 和 `ac`。此时乙可领 `abc`，单独申请 `ab` 会拒发。甲从教员发牌结果复制原牌号，连同轮次号在甲桌领牌。
3. 从本桌选一条许可提示出示。页面从本桌记录渲染正式提示及原出示号。本桌仍在线时，已领取的牌不依赖教员台受理出示。可用页面上的原号链接复领。
4. 教员在原牌查单页面提交收牌。待核时可在同一结果页续办，也可从原表单以同一收牌号复投。待核牌仍约束发牌。未用收回以后，旧表单失去该牌的首次出示资格。
5. 全部牌结清后揭晓。学员页公布固定题版的正确项。教员从本轮页封存复盘，保存原复盘号即可重开复读。

## 本机 HTTP 接口

浏览器表单使用 `application/x-www-form-urlencoded`，`hint` 可重复提交表示发牌许可集合。页面表单自动填写相应的操作号。成功与已出示均返回 200，收牌待核返回 202，提交校验失败返回 400，未知原件返回 404，身份、阶段、资格或终局冲突返回 409。

| 角色 | 方法及路径 | 参数与结果 |
| --- | --- | --- |
| 教员 | `GET /` 或 `GET /questions?version=…` | 备课、开轮、复盘查询，或预填题版 |
| 教员 | `POST /questions` | `draft_key`、`prompt`、`options`、`correct`、`hints`，返回题版号 |
| 教员 | `POST /rounds` | `version`，开轮并返回当前轮页面 |
| 教员 | `GET /round?round=…` | 教员轮次页 |
| 学员 | `GET /student?round=…` | 学员轮次页 |
| 教员 | `POST /issue` | `round`、`desk`（`a` 或 `b`）、`request`、`hint`，返回原牌或拒发 |
| 教员 | `GET /card?card=…` | 读取原牌、轮次、当前结局及收牌表单 |
| 教员 | `POST /return` | `round`、`card`、`request`，按原号收牌或续办 |
| 桌端 | `GET /desk?round=…` | 本桌领牌及本地已领牌，可省略轮次查看本桌所有牌 |
| 桌端 | `POST /receive` | `round`、`card`，领取或读回本地状态 |
| 桌端 | `POST /show` | `round`、`card`、`request`、`hint`，首次出示或复领 |
| 桌端 | `GET /display?number=…` | 按原出示号复领 |
| 教员 | `POST /reveal` | `round`，揭晓或读回原揭晓号 |
| 教员 | `POST /reviews` | `round`，封存或复取本轮复盘 |
| 教员 | `GET /review?number=…` | 按原复盘号读取快照 |
| 教员 | `POST /pair/rounds` | `version` 与可重复的 `a_hint`、`b_hint`，开双桌选号轮 |
| 教员 | `GET /pair/round?round=…` | 双桌轮核收页，含两桌完整菜单与实显状态 |
| 教员 | `POST /pair/collect` | `round`，按轮核回两桌原执，缺执待查、齐备且相容核齐 |
| 桌端 | `POST /pair/receive` | `round`，领回或复领本桌完整双桌菜单 |
| 桌端 | `POST /pair/show` | `round`、`hint`、`request`，首次出示、待查续办或复领 |
| 桌端 | `POST /pair/resolve` | `round`、`request`，按原操作号续办待查申请 |

双桌选号轮的细节见 [PAIR.md](PAIR.md)。两桌菜单各须非空，且每项在对桌至少有一项合看后保留两个共同候选，否则开轮返回 409。双桌轮拒办普通发牌、收牌；普通轮、普通牌与既有复盘沿用原入口。双桌轮复用 `/reveal`、`/reviews`、`/review`，但只在两桌相容原执核齐后才能揭晓和封存，复盘快照按原复盘号可查固定题版、两桌实显提示及原出示号。

教员台与各桌通过 `/wire/offer`、`/wire/return`、`/wire/display` 交换 JSON。领牌快照包含轮次、桌、原牌及许可提示。收牌请求带同样的身份和原请求号，桌端在本地提交后返回绑定原请求号的终局。实显回报与收牌核回共享相同的原牌结局表示。教员台只在查实未用后释放原牌，查实已出示后继续约束发牌。发牌号的安全拒发结果也保留，条件变化后须用新申请号重判。无效表单可修正后重投。原样复投已出示提示和待核收牌均可在重开后办理。

双桌轮经 `/pair/wire/menu`、`/pair/wire/check`、`/pair/wire/finalize`、`/pair/wire/display` 交换 JSON。桌端先只读查对桌在办/实显状态，再按操作号做确定性裁决并把终局单向通知对桌；对桌不可达时，与对桌全菜单相容的选择可在本桌空闲时离线实显，否则登记待查（202），联通后沿原操作号续办。同轮同号同参重投续办或复领同一原出示号，同号改参、待查另号改选、选择不在菜单内或已实显后另号首办均返回 409。

## 回归与演示

完整回归使用平台提供的入口。

```sh
python3 -B check_project.py
```

`tests` 包中的用例使用临时目录、实际 SQLite 文件和回环 HTTP。演示以下正常路径并在通过断言后打印实际页面结果。

```sh
python3 -B -m unittest tests.test_issue.IssueTests.test_joint_admission tests.test_handoff.HandoffTests.test_show_wins tests.test_handoff.HandoffTests.test_return_wins tests.test_review.ReviewTests.test_seal_reopen
```
