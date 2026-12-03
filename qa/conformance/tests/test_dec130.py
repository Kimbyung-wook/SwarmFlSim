"""DEC-130 (OPN-086): DataRequest-2 / ActionRequest-2 터미널 불변식 C5 판정 단위 시험.

uv run python -m pytest qa/conformance/tests -q
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import judges as J  # noqa: E402
from confcommon import FAIL, PASS  # noqa: E402

CMD_OK = [{"entity": "uav-001", "task": "t1", "src": "외부", "status_seen": True}]


def test_request_terminal_table_matches_dec130():
    assert J.TERMINAL_EXT_REQ == {"COMPLETED", "FAILED", "CANCELED", "REJECTED"}
    assert J.TRANS_EXT_REQ[None] == {"QUEUED", "PROCESSING", "COMPLETED", "FAILED", "CANCELED", "REJECTED"}
    assert J.TRANS_EXT_REQ["QUEUED"] == {"PROCESSING", "COMPLETED", "FAILED", "CANCELED", "REJECTED"}
    assert J.TRANS_EXT_REQ["PROCESSING"] == {"COMPLETED", "FAILED", "CANCELED", "REJECTED"}
    assert set(J.TRANS_EXT_REQ) == {None, "QUEUED", "PROCESSING"}


@pytest.mark.parametrize("seq", [
    ["QUEUED", "PROCESSING", "COMPLETED"],
    ["PROCESSING", "COMPLETED"],
    ["COMPLETED"],
    ["REJECTED"],
    ["FAILED"],
    ["CANCELED"],
    ["QUEUED", "CANCELED"],
    ["PROCESSING", "FAILED"],
    ["PROCESSING", "PROCESSING", "COMPLETED"],   # 비터미널 반복은 허용
    ["QUEUED", "QUEUED", "PROCESSING"],          # 비터미널 반복은 허용
])
def test_request_terminal_valid_sequences_pass(seq):
    bad, fails = J.check_request_terminal({"req-1": seq}, "QueryDataRequestStatus(외부)")
    assert bad == {} and fails == []
    r = J.judge_c5({}, [], CMD_OK, requests={"QueryDataRequestStatus(외부)": {"req-1": seq}})
    assert r["verdict"] == PASS, r["fail"]
    assert r["requests"]["QueryDataRequestStatus(외부)"]["targets"] == 1
    assert r["request_table"]["strict_terminal"] is True


@pytest.mark.parametrize("seq,expected_fragment", [
    (["PROCESSING", "COMPLETED", "COMPLETED"], "COMPLETED→COMPLETED(끝 상태 뒤 반복)"),
    (["REJECTED", "REJECTED"], "REJECTED→REJECTED(끝 상태 뒤 반복)"),
    (["FAILED", "FAILED"], "FAILED→FAILED(끝 상태 뒤 반복)"),
    (["CANCELED", "CANCELED"], "CANCELED→CANCELED(끝 상태 뒤 반복)"),
    (["COMPLETED", "CANCELED"], "COMPLETED→CANCELED(끝 상태 뒤)"),
    (["REJECTED", "PROCESSING"], "REJECTED→PROCESSING(끝 상태 뒤)"),
    (["FAILED", "COMPLETED"], "FAILED→COMPLETED(끝 상태 뒤)"),
    (["CANCELED", "REJECTED"], "CANCELED→REJECTED(끝 상태 뒤)"),
    (["PROCESSING", "QUEUED"], "PROCESSING→QUEUED"),
])
def test_request_terminal_violations_fail_in_c5(seq, expected_fragment):
    bad, fails = J.check_request_terminal({"req-dup": seq}, "MA_RaftVoteRequestStatus(외부)")
    assert "req-dup" in bad and any(expected_fragment in b for b in bad["req-dup"])
    assert len(fails) == 1 and "req-dup" in fails[0]

    r = J.judge_c5({}, [], CMD_OK, requests={"MA_RaftVoteRequestStatus(외부)": {"req-dup": seq}})
    assert r["verdict"] == FAIL
    assert any(expected_fragment in f for f in r["fail"])
    assert "req-dup" in r["requests"]["MA_RaftVoteRequestStatus(외부)"]["bad"]


def test_c5_supports_package_management_command_status_and_request_status_in_seqs():
    """MA_PackageManagementCommandStatus(외부)와 *RequestStatus(외부)도 C5에서 터미널 불변식으로 검사한다"""
    ok = J.judge_c5(
        {
            "MA_PackageManagementCommandStatus(외부)": {"cmd-1": ["RECEIVED", "ACCEPTED"]},
            "MA_RaftVoteRequestStatus(외부)": {"rv-1": ["PROCESSING", "COMPLETED"]},
        },
        [],
        CMD_OK,
    )
    assert ok["verdict"] == PASS, ok["fail"]

    bad_pkg = J.judge_c5(
        {"MA_PackageManagementCommandStatus(외부)": {"cmd-1": ["ACCEPTED", "ACCEPTED"]}},
        [],
        CMD_OK,
    )
    assert bad_pkg["verdict"] == FAIL and "끝 상태 뒤 반복" in bad_pkg["fail"][0]

    bad_req = J.judge_c5(
        {"QueryDataRequestStatus(외부)": {"q-1": ["COMPLETED", "FAILED"]}},
        [],
        CMD_OK,
    )
    assert bad_req["verdict"] == FAIL and "끝 상태 뒤" in bad_req["fail"][0]


def test_analyze_c5_inputs_wires_request_status_nested_dict():
    """analyze.c5_inputs가 r.c5_requests를 {표 이름: {RequestID: [상태...]}}로 채워 judge_c5에 전달된다."""
    from types import SimpleNamespace
    import analyze as A  # noqa: E402

    fake = SimpleNamespace(
        bus_in=[],
        bus_before_join=[],
        obs={"tx": []},
        ext={"cmds": []},
        rx=[
            {
                "name": "QueryDataRequestStatus",
                "body": {
                    "MessageData": {
                        "RequestID": {"UUID": "u1", "DescriptiveLabel": "q-1"},
                        "RequestProcessingState": "PROCESSING",
                    }
                },
            },
            {
                "name": "QueryDataRequestStatus",
                "body": {
                    "MessageData": {
                        "RequestID": {"UUID": "u1", "DescriptiveLabel": "q-1"},
                        "RequestProcessingState": "COMPLETED",
                    }
                },
            },
        ],
    )
    seqs, approvals, _ = A.c5_inputs(fake)
    assert fake.c5_requests == {"QueryDataRequestStatus(외부)": {"q-1": ["PROCESSING", "COMPLETED"]}}
    res = J.judge_c5(seqs, approvals, CMD_OK, requests=fake.c5_requests)
    assert res["verdict"] == PASS, res["fail"]
    assert res["requests"]["QueryDataRequestStatus(외부)"]["targets"] == 1
