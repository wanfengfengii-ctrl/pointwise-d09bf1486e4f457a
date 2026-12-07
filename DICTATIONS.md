# 听题默写的办理接口

沿用 README.md 中的两套环回 HTTP 服务和各自的 SQLite 库。请求为 JSON 对象。新业务沿以下入口办理。

| 端 | 请求 | 字段与可见结果 |
| --- | --- | --- |
| 老师 | `POST /dictations` | `dictation_id`、`edition_id`、`seat`、`cue_id`、`answer_id`。返回 `dictation_id`、`policy` 和布尔值 `installed`。安装未获确认时可用原号原参续办。 |
| 设备 | `POST /dictations/start` | `dictation_id`，可附 `seat`。成功返回 `cue_receipt`。同号同参重投取回原题音首执。 |
| 设备 | `POST /dictations/answer` | `dictation_id`、`answer_request_id`、`answer`，可附 `seat`。成功返回 `answer_receipt`。原号原文重投取回原答卷首执。 |
| 老师 | `POST /dictations/collect` | `dictation_id`。尝试核收设备终局并返回本单状态。 |
| 老师 | `GET /dictations?dictation_id=D` | 读取老师端已经确认的本单状态。 |

题词和答案来自登记时指定的同一席冻结稿，各用一张词卡，文本也须不同。每稿每席只登记一单。装妥后设备可在老师端停机期间受理听题和交答。设备接口省略 `seat` 时采用装妥的席位，提交的席位若与装妥席位不符返回 409。`answer` 必须提交，非空字符串保留输入的原文，`null` 表示白卷。

设备的 `/events` 可看到题音，题音条目和原题音首执含 `dictation_id`、`seat`、`sequence` 和 `text`。`sequence` 与普通练习共享该席的实际发声顺序。普通实播条目沿用原字段。答卷首执含 `dictation_id`、`seat`、`answer_request_id` 和 `answer`。只在题音实播后且有效首答或白卷尚未受理时，按该席普通实播的原文与冻结标准答案逐字比较是否揭晓。出题前已播的词照原样保留，尚在途或待播的词只在实际发声时才构成揭晓。其他席的实播和待播按原规则办理。

全教室采用并公开一种口径。配置文件顶层的 `dictation_policy` 取 `defer` 或 `spoil`，缺省为 `defer`；两端启动时读取同一配置，登记响应回显本单采用的 `policy`，请求体不另传口径。选择 `defer` 时，暂缓会揭晓的普通原单，无关词仍可实播。交答后，暂缓原单按原相对次序恢复资格。原普通停练仍可办理。选择 `spoil` 时，普通练习照播，由首个实际揭晓永久作废本单。有效首答先成立时，后来的普通实播保持原答卷资格。

老师查单和核收响应均列 `dictation_id`、`policy` 和 `status`。可用状态为 `pending`、`correct`、`incorrect`、`blank`、`spoiled`。终局未能核实或设备暂不可达时可保持 `pending`。有效答卷按冻结答案逐字判卷，核定响应含 `cue_receipt` 和 `answer_receipt`。作废的核定响应含 `cue_receipt` 和首个普通揭晓的原 `reveal_receipt`。核定后同号复领原结论和凭据。普通派练、课后封存及原件读回按 README.md 办理，默写成绩由本页的接口读取。

成功受理的请求可在响应丢失或原库重开后同号同参复领。异参、错配、重复首答、越序和作废后试图首次交答返回 409。未知默写号、定稿号、席或词卡号返回 404。缺少字段和字段类型错误返回 400。

## 请求样例

`python3 -B dictation_lab.py sample` 用普通派练演示同文异号、队列暂未出声和回报迟到。它输出真实服务的冻结稿、设备事件及两次查单。样例中的 `seed(lab)` 可为两端 HTTP 演练准备相同稿件。`python3 -B dictation_lab.py dictation` 用两套真实环回服务分别走通 `defer` 与 `spoil` 两种口径的完整默写办理，结果不符时以非零退出。

R 稿 A 席的 C 是“请写与南坡相对的地名”，M 和 N 都是“北坡”，U 是“早安”。在老师端以 `{"dictation_id":"D","edition_id":"R","seat":"A","cue_id":"C","answer_id":"M"}` 登记，装妥后在设备端用 `{"dictation_id":"D"}` 听题。老师用普通派练送 X=N，再送 Y=U。设备端交答请求为 `{"dictation_id":"D","answer_request_id":"answer-D","answer":"北坡"}`。两种口径都须让 Y 实播。暂缓口径下先听到题音和 Y，交答有效，推进后听到原单 X。照播口径下若先听到 X，首次交答返回 409，评分核收为 `spoiled`，首个揭晓出处为 X 的原实播。老师侧是否已见 X 的回报不改变这两种结果。

另起同样的课堂，在开题后暂停普通实播，先把 X 放进设备队列，再停老师端并交答。答卷首收后放行 X。两端重开并核收，结果仍为 `correct`。同参重投可对照原题音和答卷首执。用 `null` 交答可核得 `blank`，用与冻结答案不同的非空文本交答可核得 `incorrect`。

## 本地运行

保留 `.pointwise-runtime.json` 的环回启动及就绪约定。原工作日可独立回归并演示。交付时登记可执行的业务验证和演示入口，经两端 HTTP 走完默写办理，验证不符以非零退出。手动持久化和单端启停仍用 README.md 的启动命令。
