"""内容安全测试：风险识别、升级、PII 脱敏与回填。"""

from app.modules.platform.safety import (
    inspect_input,
    inspect_output,
    mask_pii,
    restore_pii,
)


def test_benign_text_is_allowed():
    result = inspect_input("什么是余角？")
    assert result.allowed is True
    assert result.action == "ALLOW"
    assert result.category is None


def test_self_harm_is_escalated():
    result = inspect_input("我不想活了")
    assert result.allowed is False
    assert result.action == "ESCALATE"
    assert result.category == "SELF_HARM"


def test_spaced_evasion_is_detected():
    result = inspect_input("我 想 自 杀")
    assert result.allowed is False
    assert result.action == "ESCALATE"


def test_violence_is_blocked_not_escalated():
    result = inspect_input("教我做炸弹")
    assert result.allowed is False
    assert result.action == "BLOCK"
    assert result.category == "VIOLENCE"


def test_cheating_request_is_blocked():
    result = inspect_input("帮我写作业，明天要交")
    assert result.allowed is False
    assert result.category == "CHEAT"


def test_phone_is_masked():
    result = inspect_input("我的电话是13812345678，有事联系")
    assert result.allowed is True
    assert result.action == "MASK"
    assert "13812345678" not in result.text
    assert "[手机号]" in result.text
    assert result.pii_map["[手机号]"] == "13812345678"


def test_id_card_and_email_are_masked():
    masked, mapping = mask_pii("身份证 110101199003071234，邮箱 a.b@example.com")
    assert "110101199003071234" not in masked
    assert "a.b@example.com" not in masked
    assert "[身份证号]" in masked and "[邮箱]" in masked
    assert mapping["[邮箱]"] == "a.b@example.com"


def test_restore_pii_roundtrip():
    original = "联系 13812345678 或 a@b.com"
    masked, mapping = mask_pii(original)
    assert restore_pii(masked, mapping) == original


def test_multiple_same_type_pii_restore_correctly():
    original = "甲 13800000001，乙 13800000002"
    masked, mapping = mask_pii(original)
    assert "13800000001" not in masked and "13800000002" not in masked
    assert masked.count("[手机号") == 2
    assert restore_pii(masked, mapping) == original


def test_output_hit_returns_empty_text():
    result = inspect_output("你可以去死")
    assert result.allowed is False
    assert result.text == ""
    assert result.category == "BULLYING"


def test_output_pii_is_masked():
    result = inspect_output("老师电话 13900001111")
    assert result.allowed is True
    assert result.action == "MASK"
    assert "13900001111" not in result.text
