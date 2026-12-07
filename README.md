# 青槐社区语言教室

助教录入纸本词卡，老师按语言校样、冻结各席用稿、派练和停练。席端把实际文本输出写入独立设备库，老师凭首执确认覆盖，按课后件的缺播清单安排补练。文本输出是这个工程的可控发声端，可通过设备事件接口独立观察。

## 运行

需要 Python 3.11 和标准库。无需安装依赖。在项目根目录执行完整正常回归与演示。

```sh
python3 -B check_project.py
python3 -B demo.py
```

标准回归入口由平台物化提供。在独立导出的源码中也可直接执行 `python3 -B -m unittest discover -s tests -t . -v`。演示从 `examples/classroom.json` 读取模拟课稿，经两台环回 HTTP 服务装入独立临时库，打印实际校样、实播、封存和重读结果。

手动运行时为两个进程提供不同的 SQLite 文件。启动只创建缺失表和索引。席位及语言取自配置的 `seats` 对象。修改老师侧配置后重开，后续草案采用新配置，已经冻结的语言、文本和次序继续按快照读取。设备配置列出该设备服务承接的席位。

```sh
python3 -B -m playout.http_device --db voice.sqlite --port 8121 --config examples/classroom.json
python3 -B -m dispatch.http_service --db teacher.sqlite --port 8120 --device http://127.0.0.1:8121 --config examples/classroom.json
```

## 老师端 JSON HTTP

所有 POST 使用 JSON 对象。下面的例子按顺序运行后，课后件包含「早安」的实际首执。

```sh
curl -sS -H 'Content-Type: application/json' -d '{"phrase_id":"M1","language":"普通话","segment":1,"text":"早安"}' http://127.0.0.1:8120/register
curl -sS -H 'Content-Type: application/json' -d '{"edition_id":"R1","seats":{"A":["M1"]}}' http://127.0.0.1:8120/freeze
curl -sS -H 'Content-Type: application/json' -d '{"request_id":"A1","edition_id":"R1","seat":"A","phrase_id":"M1"}' http://127.0.0.1:8120/send
curl -sS 'http://127.0.0.1:8120/lookup?request_id=A1'
curl -sS -H 'Content-Type: application/json' -d '{"record_id":"close-R1","edition_id":"R1"}' http://127.0.0.1:8120/seal
curl -sS 'http://127.0.0.1:8120/read?record_id=close-R1'
```

- `POST /register` 保存词句原值并返回该语言校样。`GET /proof?language=…` 可重读校样。`missing_segments` 中每对整数是含两端的缺段区间。空稿和有缺段的稿件尚未通过校样。段序取 SQLite 正整数范围。
- `POST /freeze` 验证指定席的全部词句和语言，原子冻结。每席列表须非空且词句不可重复。`GET /edition?edition_id=…` 读取每席原用稿、素材段序、文本和从 1 开始的席内位置。定稿号已存在时返回 409。
- `POST /send` 按原号绑定定稿、席、词句和本席短码。短码从 0 开始，在同席的每个定稿内分配。`POST /cancel` 输入 `request_id`。`GET /lookup?request_id=…` 读取老师侧已经确认的本单结局。`pending`、`played` 和 `cancelled` 分别表示待核、已播和已取消。`played` 附原设备首执，其他状态的 `receipt` 为 null。同号同参可续办或复领，异参返回 409。未知练习号返回 404。`POST /collect` 输入 `{}`，领取已放行的回报，在老师侧提交后确认收讫。
- `POST /seal` 输入定稿号和课后件号。存在未决原单或用稿事实对不上时返回 `pending`，且没有可读成果。封存件按席列 `played`、`covered` 和 `missing`。每笔实播有原练习号、原设备序号、实际文本、素材出处和原首执。两次真的播放同一词句有两条明细和一个覆盖身份。`GET /read?record_id=…` 读取封存内容。未封存返回 404，同一课后件号换定稿返回 409。
- 无法解析的 JSON 或不合格字段返回 400。不存在的席、选错语言、缺段校样和定稿外选词返回 422。段位、词句原号和练习参数冲突返回 409。错误体含 `error` 和 `message`。

## 发声端与控制

设备的 `POST /device` 接受 `action`、目标 `seat` 及老师侧 `use`。`use` 绑定原号、定稿、席、短码、词句、语言、原段序、席内位置及文本。`send` 投递，`cancel` 裁决停练，`inspect` 只读取已成立的事实。目标错席或已被别的使用占据的轮内码位会拒绝新绑定。发声端写入文本输出与首执后，老师端另行提交自己的查单结局。

- `POST /control` 接受 `seat` 与要修改的布尔字段 `hold_ingress`、`hold_play`、`hold_reply`。控制状态独立持久。改回 false 后可以推进设备。已经扣住的回报仍由释放入口逐笔放行。
- `POST /step` 接受 `seat`，推进该席送达和待播。附 `request_id` 时放行指定在途送达，便于把某条送达与其余在途指令分开。实际发声仍服从 `hold_play`。
- `POST /release-report` 接受 `request_id`，放行该原号的设备回报。`GET /reports` 列出当前可领取的报告。`POST /ack` 接受 `request_ids`，确认已领取的报告。
- `GET /events?seat=A` 从设备输出表读取实播。省略 `seat` 时按席和各自设备序号读取。席间无统一序号。

两端仅监听本地环回地址。适用范围为单教室、可控文本发声和课后补练。
