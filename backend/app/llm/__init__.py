"""LLM·STT 모듈 (D 담당). 함수 설명은 README.md를 보세요.

revise_scene은 C의 app/services/revision_bridge.py가 `from app.llm import revise_scene`으로 가져갑니다.
"""
from app.llm.revision import revise_scene

__all__ = ["revise_scene"]
