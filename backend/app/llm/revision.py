"""장면 수정 모듈: "바다가 아니라 호수였어" 같은 문장으로 장면 하나를 고칩니다 (선택 기능, C의 장면 수정 API)."""
import logging

from app.llm.client import Complete, call_json, load_prompt
from app.llm.schemas import ExtractedElement, Scene, SceneRevision

logger = logging.getLogger(__name__)


def revise_scene(
    scene: Scene,
    instruction: str,
    elements: list[ExtractedElement],
    complete: Complete | None = None,
) -> SceneRevision:
    """사용자 수정 문장을 장면 하나에 반영합니다 (LLM 1회 호출, 형식 오류면 재요청).

    scene: 현재 장면 버전 (order, summary_ko, element_names, image_prompt_en)
    instruction: 사용자 수정 문장 (백엔드에서 1~200자로 검증)
    elements: split_scenes와 같은 꿈의 요소 목록

    - 수정 요청이 아닌 문장이면 changed=False이고, 나머지 값은 원래 장면 그대로입니다.
    - element_names에는 요소 목록 안의 이름만 들어 있습니다. 목록 밖 이름("호수" 등)은 버리고 경고 로그를 남깁니다.
    - 실패는 다른 함수와 같습니다: LlmSchemaError(형식), LlmTimeoutError(시간 초과), LlmCallError(호출 실패).
    """
    instruction = instruction.strip()
    if not instruction:
        raise ValueError("수정 문장이 비어 있습니다.")

    lines = [
        "## 현재 장면",
        f"- summary_ko: {scene.summary_ko}",
        f"- element_names: {', '.join(scene.element_names) or '(없음)'}",
        f"- image_prompt_en: {scene.image_prompt_en}",
        "",
        "## 요소 목록",
    ]
    for e in elements:
        lines.append(f"- type: {e.type.value} | name: {e.name} | description: {e.description}")
    lines += ["", "## 사용자 수정 문장", instruction]

    names = {e.name for e in elements}

    def check(result: SceneRevision) -> None:
        """목록 밖 이름은 다시 요청하지 않고 버린다 (새 대상은 요소로 추가하지 않는 것이 약속)."""
        dropped = [n for n in result.element_names if n not in names]
        if dropped:
            logger.warning("장면 수정 element_names에서 요소 목록에 없는 이름을 뺌: %s", dropped)
        result.element_names = [n for n in dict.fromkeys(result.element_names) if n in names]

    result = call_json(load_prompt("revise_scene"), "\n".join(lines), SceneRevision, complete, check)
    if not result.changed:
        # 수정 요청이 아니면 LLM이 무엇을 돌려줬든 원래 장면 그대로 돌려준다
        return SceneRevision(
            changed=False,
            summary_ko=scene.summary_ko,
            image_prompt_en=scene.image_prompt_en,
            element_names=list(scene.element_names),
        )
    return result
