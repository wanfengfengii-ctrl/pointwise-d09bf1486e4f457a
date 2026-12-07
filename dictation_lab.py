import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from dispatch.http_service import create_teacher_server
from lab import ClassroomLab
from lesson.drafts import SeatDirectory
from playout.http_device import create_device_server


SEATS = {"A": "普通话", "B": "粤语"}
EDITION_ID = "R"
CARDS = (
    ("C", "请写与南坡相对的地名"),
    ("M", "北坡"),
    ("N", "北坡"),
    ("U", "早安"),
)


def seed(lab):
    for segment, (phrase_id, text) in enumerate(CARDS, 1):
        lab.register({
            "phrase_id": phrase_id, "language": "普通话", "segment": segment, "text": text,
        })
    return lab.freeze({"edition_id": EDITION_ID, "seats": {"A": [key for key, _ in CARDS]}})


def _defer_classroom(lab):
    seed(lab)
    installed = lab.install_dictation({
        "dictation_id": "D", "edition_id": EDITION_ID, "seat": "A",
        "cue_id": "C", "answer_id": "M",
    })
    cue = lab.start_dictation({"dictation_id": "D"})
    lab.control("A", hold_play=True)
    queued_x = lab.send("X", "N", edition_id=EDITION_ID)
    queued_y = lab.send("Y", "U", edition_id=EDITION_ID)
    lab.control("A", hold_play=False)
    first_step = lab.step("A")  # Y plays; revealing X stays deferred
    answer = lab.answer_dictation({
        "dictation_id": "D", "answer_request_id": "answer-D", "answer": "北坡",
    })
    second_step = lab.step("A")  # deferred X resumes in its original relative order
    result = lab.collect_dictation("D")
    return {
        "install": installed,
        "cue": cue,
        "queued": [queued_x["status"], queued_y["status"]],
        "first_play_order": [row["request_id"] for row in first_step["played"]],
        "answer": answer,
        "resumed_play_order": [row["request_id"] for row in second_step["played"]],
        "events": lab.events("A"),
        "collect": result,
    }


def _spoil_classroom(lab):
    seed(lab)
    installed = lab.install_dictation({
        "dictation_id": "S", "edition_id": EDITION_ID, "seat": "A",
        "cue_id": "C", "answer_id": "M",
    })
    cue = lab.start_dictation({"dictation_id": "S"})
    reveal = lab.send("X", "N", edition_id=EDITION_ID)  # same text, different card
    rejected = lab.answer_dictation({
        "dictation_id": "S", "answer_request_id": "answer-S", "answer": "北坡",
    }, expect=409)
    result = lab.collect_dictation("S")
    return {
        "install": installed,
        "cue": cue,
        "revealing_play": reveal["receipt"],
        "first_answer_after_reveal": rejected,
        "events": lab.events("A"),
        "collect": result,
    }


def dictation_sample():
    with ClassroomLab(SEATS, policy="defer") as deferred, ClassroomLab(SEATS, policy="spoil") as spoiled:
        defer_result = _defer_classroom(deferred)
        spoil_result = _spoil_classroom(spoiled)
    _assert_demo_outcomes(defer_result, spoil_result)
    print(json.dumps({
        "defer_policy": defer_result,
        "spoil_policy": spoil_result,
    }, ensure_ascii=False, indent=2))


def _assert_demo_outcomes(defer_result, spoil_result):
    if defer_result["first_play_order"] != ["Y"]:
        raise AssertionError("defer policy must hold back the revealing card X")
    if defer_result["resumed_play_order"] != ["X"]:
        raise AssertionError("the deferred card X must resume after the answer in order")
    if defer_result["collect"]["status"] != "correct":
        raise AssertionError("defer classroom should grade the first answer as correct")
    if [event["sequence"] for event in defer_result["events"]] != [1, 2, 3]:
        raise AssertionError("cue and ordinary plays must share the seat sequence")
    if spoil_result["first_answer_after_reveal"]["error"] != "dictation_spoiled":
        raise AssertionError("first answer after a reveal must be rejected under spoil policy")
    if spoil_result["collect"]["status"] != "spoiled":
        raise AssertionError("spoil classroom must settle as spoiled")
    if spoil_result["collect"]["reveal_receipt"]["request_id"] != "X":
        raise AssertionError("the reveal receipt must point at the first revealing ordinary play")


def sample():
    with ClassroomLab(SEATS) as lab:
        edition = seed(lab)
        lab.send("cue-plain", "C", edition_id=EDITION_ID)
        lab.control("A", hold_play=True, hold_reply=True)
        queued = lab.send("X", "N", edition_id=EDITION_ID)
        before_play = lab.events("A")
        if queued["status"] != "pending" or [row["request_id"] for row in before_play] != ["cue-plain"]:
            raise AssertionError("queued X must still be silent")

        lab.control("A", hold_play=False)
        lab.step("A")
        lab.control("A", hold_reply=False)
        lab.send("Y", "U", edition_id=EDITION_ID)
        events = lab.events("A")
        expected = [("cue-plain", CARDS[0][1]), ("X", "北坡"), ("Y", "早安")]
        if [(row["request_id"], row["text"]) for row in events] != expected:
            raise AssertionError(f"unexpected device output: {events}")
        waiting = lab.lookup("X")
        if waiting["status"] != "pending":
            raise AssertionError("teacher learned X despite its held report")

        lab.restart()
        lab.device("/release-report", {"request_id": "X"})
        lab.teacher("/collect", {})
        recovered = lab.lookup("X")
        if recovered["status"] != "played" or recovered["receipt"]["phrase_id"] != "N":
            raise AssertionError(f"wrong recovered source for X: {recovered}")
        if lab.events("A") != events:
            raise AssertionError("report collection changed the device output")
        print(json.dumps({
            "edition": edition, "before_play": before_play, "events": events,
            "teacher_before_report": waiting, "teacher_after_report": recovered,
        }, ensure_ascii=False, indent=2))


def serve(port):
    with TemporaryDirectory(prefix="qinghuai-api-") as directory:
        db_dir = Path(directory)
        with create_device_server(db_dir / "voice.sqlite", SEATS) as device:
            worker = Thread(target=device.serve_forever, kwargs={"poll_interval": 0.05})
            worker.start()
            try:
                device_url = f"http://127.0.0.1:{device.server_port}"
                with create_teacher_server(
                    db_dir / "teacher.sqlite", SeatDirectory(SEATS), device_url, port,
                ) as teacher:
                    teacher.serve_forever()
            finally:
                device.shutdown()
                worker.join()

def main():
    parser = argparse.ArgumentParser(description="青槐语言教室本地请求样例")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("sample")
    subcommands.add_parser("dictation")
    server = subcommands.add_parser("serve")
    server.add_argument("--host", choices=("127.0.0.1",), required=True)
    server.add_argument("--port", type=int, required=True)
    args = parser.parse_args()
    if args.command == "sample":
        sample()
    elif args.command == "dictation":
        dictation_sample()
    else:
        serve(args.port)


if __name__ == "__main__":
    main()
