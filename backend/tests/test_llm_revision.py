"""장면 수정(revise_scene) 테스트. 실제 API를 부르지 않고 가짜 LLM 응답으로 확인합니다."""
import json
from pathlib import Path

import pytest

from app.llm import revise_scene
from app.llm.client import MAX_RETRIES, LlmSchemaError, load_prompt
from app.llm.schemas import ReextractionResult, Scene, SceneRevision
from app.services import revision_bridge

EXAMPLES = Path(__file__).resolve().parents[2] / "docs" / "schemas" / "examples"
ELEMENTS = ReextractionResult.model_validate_json(
    (EXAMPLES / "elements.json").read_text(encoding="utf-8")
).elements
SCENE = Scene(
    order=2,
    summary_ko="할머니가 학교 복도에서 노란 우산을 건넨다.",
    element_names=["학교 복도", "할머니", "우산"],
    image_prompt_en="The grandmother hands over a yellow umbrella in a dark school hallway.",
)


class FakeLlm:
    def __init__(self, *replies: str):
        self.replies = list(replies)
        self.calls: list[list[dict]] = []

    def __call__(self, messages):
        self.calls.append([dict(m) for m in messages])
        return self.replies[len(self.calls) - 1]


def _reply(**overrides) -> str:
    data = {
        "changed": True,
        "summary_ko": "할머니가 학교 복도에서 빨간 우산을 건넨다.",
        "image_prompt_en": "The grandmother hands over a red umbrella in a dark school hallway.",
        "element_names": ["학교 복도", "할머니", "우산"],
    }
    data.update(overrides)
    return json.dumps(data, ensure_ascii=False)


def test_exported_for_backend_bridge():
    """C의 revision_bridge가 `from app.llm import revise_scene`으로 이 함수를 찾는다."""
    assert revision_bridge.revise_scene is revise_scene


def test_revision_returned_and_inputs_sent():
    llm = FakeLlm(_reply())
    result = revise_scene(SCENE, "우산은 빨간색이었어", ELEMENTS, complete=llm)
    assert isinstance(result, SceneRevision)
    assert result.changed is True
    assert "red umbrella" in result.image_prompt_en
    assert len(llm.calls) == 1
    system, user = llm.calls[0][0]["content"], llm.calls[0][1]["content"]
    assert system == load_prompt("revise_scene")
    assert SCENE.summary_ko in user and SCENE.image_prompt_en in user
    assert "우산은 빨간색이었어" in user
    assert "type: person | name: 할머니" in user


def test_new_target_outside_elements_is_dropped(caplog):
    """'바다가 아니라 호수였어'의 호수처럼 목록에 없는 이름은 요소로 넣지 않는다."""
    llm = FakeLlm(_reply(element_names=["할머니", "호수", "우산", "할머니"]))
    with caplog.at_level("WARNING", logger="app.llm.revision"):
        result = revise_scene(SCENE, "복도가 아니라 호숫가였어", ELEMENTS, complete=llm)
    assert result.element_names == ["할머니", "우산"]
    assert "호수" in caplog.text
    assert len(llm.calls) == 1


def test_not_a_revision_returns_original_scene():
    """수정 요청이 아니면 LLM이 다른 값을 돌려줘도 원래 장면 그대로 돌려준다."""
    llm = FakeLlm(_reply(changed=False, summary_ko="다른 요약", element_names=["바다"]))
    result = revise_scene(SCENE, "오늘 날씨 어때?", ELEMENTS, complete=llm)
    assert result.changed is False
    assert result.summary_ko == SCENE.summary_ko
    assert result.image_prompt_en == SCENE.image_prompt_en
    assert result.element_names == SCENE.element_names


def test_bad_format_is_retried_then_gives_up():
    bad = _reply(summary_ko="")
    llm = FakeLlm(bad, _reply())
    revise_scene(SCENE, "우산은 빨간색이었어", ELEMENTS, complete=llm)
    assert len(llm.calls) == 2

    llm = FakeLlm(*[bad] * (1 + MAX_RETRIES))
    with pytest.raises(LlmSchemaError):
        revise_scene(SCENE, "우산은 빨간색이었어", ELEMENTS, complete=llm)
    assert len(llm.calls) == 1 + MAX_RETRIES


def test_empty_instruction_rejected():
    with pytest.raises(ValueError):
        revise_scene(SCENE, "   ", ELEMENTS, complete=FakeLlm(_reply()))
