from pathlib import Path

import pytest
from pyautogui import FailSafeException

from weread_quiz import abort, cli
from weread_quiz.capture import RunRecorder
from weread_quiz.errors import WqError
from weread_quiz import usage


def test_status_writes_one_timestamped_line_to_file_and_terminal(tmp_path, capsys):
    recorder = RunRecorder(base_dir=tmp_path, timestamp="run-1", mode="daily")

    recorder.status("正在等待答题页")

    output = capsys.readouterr().out.splitlines()
    assert len(output) == 1
    assert output[0].endswith("[daily] 正在等待答题页")
    assert (recorder.run_dir / "run.log").read_text().splitlines() == output


def test_status_does_not_duplicate_when_trace_echo_is_enabled(tmp_path, capsys):
    recorder = RunRecorder(base_dir=tmp_path, timestamp="run-2", mode="pk", echo=True)

    recorder.status("已确认答题页")

    output = capsys.readouterr().out.splitlines()
    assert len(output) == 1
    assert output[0].endswith("[pk] 已确认答题页")
    assert (recorder.run_dir / "run.log").read_text().splitlines() == output


def test_status_reports_log_write_failure_to_terminal(tmp_path, monkeypatch, capsys):
    recorder = RunRecorder(base_dir=tmp_path, timestamp="run-3", mode="daily")

    def fail_open(*args, **kwargs):
        raise OSError("disk unavailable")

    monkeypatch.setattr(Path, "open", fail_open)
    recorder.status("答题尚未开始")

    output = capsys.readouterr().out
    assert "答题尚未开始" in output
    assert "run.log 写入失败" in output
    assert "disk unavailable" not in output


def test_emit_status_uses_recorder_when_available(capsys):
    messages = []

    class Recorder:
        def status(self, message):
            messages.append(message)

    usage.emit_status(Recorder(), "已确认答题页")

    assert messages == ["已确认答题页"]
    assert capsys.readouterr().out == ""


def test_emit_status_prints_when_recorder_is_missing(capsys):
    usage.emit_status(None, "正在等待答题页")

    assert capsys.readouterr().out == "正在等待答题页\n"


def test_emit_status_falls_back_to_terminal_when_recorder_raises(capsys):
    class BrokenRecorder:
        def status(self, _message):
            raise OSError("disk unavailable")

    usage.emit_status(BrokenRecorder(), "答题尚未开始")

    output = capsys.readouterr().out
    assert "答题尚未开始" in output
    assert "状态写入异常：OSError" in output
    assert "disk unavailable" not in output


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (WqError("synthetic-api-key"), "WqError"),
        (KeyboardInterrupt("synthetic-api-key"), "KeyboardInterrupt"),
        (FailSafeException("synthetic-api-key"), "FailSafeException"),
        (abort.Aborted("synthetic-api-key"), "Aborted"),
    ],
)
def test_abnormal_stop_status_omits_exception_text_and_includes_evidence(
        tmp_path, capsys, error, expected):
    recorder = RunRecorder(base_dir=tmp_path, timestamp=expected, mode="daily")
    evidence = recorder.run_dir / "001_evidence.png"
    evidence.write_bytes(b"evidence")
    recorder.log("运行开始；答题尚未开始")

    cli._report_run_failure(recorder, error)

    output = capsys.readouterr().out.strip()
    saved = (recorder.run_dir / "run.log").read_text().splitlines()[-1]
    assert expected in output
    assert str(recorder.run_dir) in output
    assert str(evidence) in output
    assert "synthetic-api-key" not in output + saved
    assert output == saved
    assert "答题尚未开始" in output


def test_abnormal_status_distinguishes_mid_run_interruption(tmp_path, capsys):
    recorder = RunRecorder(base_dir=tmp_path, timestamp="mid-run", mode="pk")
    recorder.status("已确认 PK 答题页；正在识别第 1 题")

    cli._report_run_failure(recorder, RuntimeError("model failure"))

    output = capsys.readouterr().out
    assert "答题中止" in output
    assert "答题尚未开始" not in output


def test_main_records_status_when_a_registered_run_raises(tmp_path, monkeypatch, capsys):
    recorder = RunRecorder(base_dir=tmp_path, timestamp="main-error", mode="daily")

    def fail_daily(**_kwargs):
        cli._register_recorder(recorder)
        raise WqError("synthetic-api-key")

    monkeypatch.setattr(cli, "_force_utf8_output", lambda: None)
    monkeypatch.setattr(cli, "_cmd_daily", fail_daily)

    assert cli.main(["daily"]) == 2

    status = (recorder.run_dir / "run.log").read_text()
    assert "运行中止（WqError）" in status
    assert "synthetic-api-key" not in status


def test_main_reports_unmapped_exception_then_preserves_it(
        tmp_path, monkeypatch, capsys):
    recorder = RunRecorder(base_dir=tmp_path, timestamp="runtime-error", mode="daily")

    def fail_daily(**_kwargs):
        cli._register_recorder(recorder)
        raise RuntimeError("unexpected failure")

    monkeypatch.setattr(cli, "_force_utf8_output", lambda: None)
    monkeypatch.setattr(cli, "_cmd_daily", fail_daily)

    with pytest.raises(RuntimeError, match="unexpected failure"):
        cli.main(["daily"])

    assert "运行中止（RuntimeError）" in (recorder.run_dir / "run.log").read_text()
