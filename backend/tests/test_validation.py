from app.services.questions import pick_fixed, validate_question


def test_validate():
    assert validate_question({"question": "언제 그랬나요?"}) is None
    assert validate_question({"question": ""}) == "question 없음"
    assert validate_question({"question": "언제요? 어디서요?"}) == "질문이 둘 이상"
    assert validate_question({"question": "알림 앱을 만들어 보세요"}) == "답이나 해결책을 줌"
    assert validate_question({"question": "왜 그럴까요?"}, ["왜 그럴까요"]) == "이전 질문 반복"


def test_pick_fixed_order_and_no_repeat():
    fixed = ["a", "b", "c"]
    assert pick_fixed(fixed, [], 0) == "a"
    assert pick_fixed(fixed, ["a"], 1) == "b"
    assert pick_fixed(fixed, ["a", "b"], 0) == "c"
