"""Tests for BehaviorConfig"""
from app.config._behavior_config import BehaviorConfig


class TestContinueAfterCompletionConfig:
    def test_default_false(self):
        cfg = BehaviorConfig()
        assert cfg.continue_after_completion is False

    def test_from_dict_true(self):
        cfg = BehaviorConfig.from_dict({"continue_after_completion": True})
        assert cfg.continue_after_completion is True

    def test_from_dict_missing_key(self):
        cfg = BehaviorConfig.from_dict({})
        assert cfg.continue_after_completion is False

    def test_from_dict_false_explicit(self):
        cfg = BehaviorConfig.from_dict({"continue_after_completion": False})
        assert cfg.continue_after_completion is False
