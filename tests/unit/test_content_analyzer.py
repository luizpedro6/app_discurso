"""Unit tests for ContentAnalyzer.

Tests cover: structure identification, coherence/clarity evaluation,
score computation, feedback generation, and the public analyze() interface.

Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.7
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from app.analyzers.content_analyzer import ContentAnalyzer, _DEFAULT_FEEDBACK


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_analyzer() -> ContentAnalyzer:
    """Return a ContentAnalyzer with a mocked OpenAI client."""
    with patch("app.analyzers.content_analyzer.openai.OpenAI") as mock_openai_cls:
        mock_openai_cls.return_value = MagicMock()
        analyzer = ContentAnalyzer()
    # Replace the client with a fresh mock for test control
    analyzer._client = MagicMock()
    return analyzer


def _mock_llm_response(analyzer: ContentAnalyzer, json_text: str) -> None:
    """Configure the mocked client to return *json_text* as LLM content."""
    mock_choice = MagicMock()
    mock_choice.message.content = json_text
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]
    analyzer._client.chat.completions.create.return_value = mock_response


# ---------------------------------------------------------------------------
# _identify_structure
# ---------------------------------------------------------------------------


class TestIdentifyStructure:
    def setup_method(self):
        self.analyzer = _make_analyzer()

    def test_all_sections_present(self):
        _mock_llm_response(
            self.analyzer,
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 5}',
        )
        result = self.analyzer._identify_structure("some text")
        assert result["has_introduction"] is True
        assert result["has_development"] is True
        assert result["has_conclusion"] is True
        assert result["thematic_segments"] == 5

    def test_no_sections_present(self):
        _mock_llm_response(
            self.analyzer,
            '{"has_introduction": false, "has_development": false, "has_conclusion": false, "thematic_segments": 1}',
        )
        result = self.analyzer._identify_structure("short text")
        assert result["has_introduction"] is False
        assert result["has_development"] is False
        assert result["has_conclusion"] is False
        assert result["thematic_segments"] == 1

    def test_returns_dict_with_required_keys(self):
        _mock_llm_response(
            self.analyzer,
            '{"has_introduction": true, "has_development": false, "has_conclusion": false, "thematic_segments": 2}',
        )
        result = self.analyzer._identify_structure("text")
        assert set(result.keys()) == {
            "has_introduction",
            "has_development",
            "has_conclusion",
            "thematic_segments",
        }

    def test_api_failure_returns_defaults(self):
        self.analyzer._client.chat.completions.create.side_effect = Exception("API error")
        # _identify_structure itself raises; the caller (analyze) catches it
        with pytest.raises(Exception):
            self.analyzer._identify_structure("text")

    def test_thematic_segments_is_int(self):
        _mock_llm_response(
            self.analyzer,
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 4}',
        )
        result = self.analyzer._identify_structure("text")
        assert isinstance(result["thematic_segments"], int)


# ---------------------------------------------------------------------------
# _evaluate_coherence
# ---------------------------------------------------------------------------


class TestEvaluateCoherence:
    def setup_method(self):
        self.analyzer = _make_analyzer()

    def test_returns_score_in_bounds(self):
        _mock_llm_response(self.analyzer, '{"coherence_score": 75}')
        score = self.analyzer._evaluate_coherence("text", None)
        assert 0 <= score <= 100

    def test_uses_topic_when_provided(self):
        _mock_llm_response(self.analyzer, '{"coherence_score": 80}')
        score = self.analyzer._evaluate_coherence("text", "machine learning")
        assert score == 80
        # Verify the prompt included the topic
        call_args = self.analyzer._client.chat.completions.create.call_args
        prompt = call_args[1]["messages"][0]["content"]
        assert "machine learning" in prompt

    def test_no_topic_uses_generic_prompt(self):
        _mock_llm_response(self.analyzer, '{"coherence_score": 60}')
        score = self.analyzer._evaluate_coherence("text", None)
        assert score == 60
        call_args = self.analyzer._client.chat.completions.create.call_args
        prompt = call_args[1]["messages"][0]["content"]
        assert "machine learning" not in prompt

    def test_clamps_score_above_100(self):
        _mock_llm_response(self.analyzer, '{"coherence_score": 150}')
        score = self.analyzer._evaluate_coherence("text", None)
        assert score == 100

    def test_clamps_score_below_0(self):
        _mock_llm_response(self.analyzer, '{"coherence_score": -10}')
        score = self.analyzer._evaluate_coherence("text", None)
        assert score == 0

    def test_returns_int(self):
        _mock_llm_response(self.analyzer, '{"coherence_score": 70}')
        score = self.analyzer._evaluate_coherence("text", None)
        assert isinstance(score, int)


# ---------------------------------------------------------------------------
# _evaluate_clarity
# ---------------------------------------------------------------------------


class TestEvaluateClarity:
    def setup_method(self):
        self.analyzer = _make_analyzer()

    def test_returns_score_in_bounds(self):
        _mock_llm_response(self.analyzer, '{"clarity_score": 65}')
        score = self.analyzer._evaluate_clarity("text")
        assert 0 <= score <= 100

    def test_clamps_above_100(self):
        _mock_llm_response(self.analyzer, '{"clarity_score": 200}')
        score = self.analyzer._evaluate_clarity("text")
        assert score == 100

    def test_clamps_below_0(self):
        _mock_llm_response(self.analyzer, '{"clarity_score": -5}')
        score = self.analyzer._evaluate_clarity("text")
        assert score == 0

    def test_returns_int(self):
        _mock_llm_response(self.analyzer, '{"clarity_score": 55}')
        score = self.analyzer._evaluate_clarity("text")
        assert isinstance(score, int)


# ---------------------------------------------------------------------------
# _compute_score
# ---------------------------------------------------------------------------


class TestComputeScore:
    def setup_method(self):
        self.analyzer = _make_analyzer()

    def test_all_sections_perfect_scores(self):
        structure = {"has_introduction": True, "has_development": True, "has_conclusion": True}
        score = self.analyzer._compute_score(structure, 100, 100)
        assert score == 100

    def test_no_sections_zero_coherence_clarity(self):
        structure = {"has_introduction": False, "has_development": False, "has_conclusion": False}
        score = self.analyzer._compute_score(structure, 0, 0)
        assert score == 0

    def test_weighted_formula(self):
        # structure_score = (1+1+0)/3 * 100 = 66.67
        # weighted = 66.67*0.4 + 80*0.3 + 70*0.3 = 26.67 + 24 + 21 = 71.67 → 72
        structure = {"has_introduction": True, "has_development": True, "has_conclusion": False}
        score = self.analyzer._compute_score(structure, 80, 70)
        assert score == round(66.67 * 0.4 + 80 * 0.3 + 70 * 0.3)

    def test_score_always_in_bounds(self):
        for has_i, has_d, has_c in [(True, True, True), (False, False, False), (True, False, True)]:
            for coh in [0, 50, 100]:
                for cla in [0, 50, 100]:
                    structure = {
                        "has_introduction": has_i,
                        "has_development": has_d,
                        "has_conclusion": has_c,
                    }
                    score = self.analyzer._compute_score(structure, coh, cla)
                    assert 0 <= score <= 100

    def test_returns_int(self):
        structure = {"has_introduction": True, "has_development": False, "has_conclusion": True}
        score = self.analyzer._compute_score(structure, 60, 70)
        assert isinstance(score, int)

    def test_only_structure_contributes_40_percent(self):
        # coherence=0, clarity=0 → score = structure_score * 0.4
        structure = {"has_introduction": True, "has_development": True, "has_conclusion": True}
        score = self.analyzer._compute_score(structure, 0, 0)
        assert score == round(100 * 0.4)  # 40


# ---------------------------------------------------------------------------
# _generate_feedback
# ---------------------------------------------------------------------------


class TestGenerateFeedback:
    def setup_method(self):
        self.analyzer = _make_analyzer()

    def _make_analysis(self, **kwargs):
        defaults = {
            "has_introduction": True,
            "has_development": True,
            "has_conclusion": False,
            "thematic_segments": 3,
            "coherence_score": 70,
            "clarity_score": 65,
        }
        defaults.update(kwargs)
        return defaults

    def test_returns_between_3_and_5(self):
        _mock_llm_response(
            self.analyzer,
            '{"recommendations": ['
            '{"aspect": "estrutura", "text": "Adicione uma conclusão"},'
            '{"aspect": "coerência", "text": "Mantenha o fio condutor"},'
            '{"aspect": "clareza", "text": "Desenvolva os argumentos"}'
            "]}",
        )
        result = self.analyzer._generate_feedback(self._make_analysis())
        assert 3 <= len(result) <= 5

    def test_each_recommendation_has_required_keys(self):
        _mock_llm_response(
            self.analyzer,
            '{"recommendations": ['
            '{"aspect": "estrutura", "text": "Rec 1"},'
            '{"aspect": "coerência", "text": "Rec 2"},'
            '{"aspect": "clareza", "text": "Rec 3"}'
            "]}",
        )
        result = self.analyzer._generate_feedback(self._make_analysis())
        for rec in result:
            assert "aspect" in rec
            assert "timestamp" in rec
            assert "text" in rec

    def test_timestamp_is_none(self):
        _mock_llm_response(
            self.analyzer,
            '{"recommendations": ['
            '{"aspect": "estrutura", "text": "Rec 1"},'
            '{"aspect": "coerência", "text": "Rec 2"},'
            '{"aspect": "clareza", "text": "Rec 3"}'
            "]}",
        )
        result = self.analyzer._generate_feedback(self._make_analysis())
        for rec in result:
            assert rec["timestamp"] is None

    def test_too_few_recs_padded_to_3(self):
        _mock_llm_response(
            self.analyzer,
            '{"recommendations": [{"aspect": "estrutura", "text": "Only one"}]}',
        )
        result = self.analyzer._generate_feedback(self._make_analysis())
        assert len(result) >= 3

    def test_too_many_recs_capped_at_5(self):
        recs = [{"aspect": f"a{i}", "text": f"rec {i}"} for i in range(10)]
        import json
        _mock_llm_response(self.analyzer, json.dumps({"recommendations": recs}))
        result = self.analyzer._generate_feedback(self._make_analysis())
        assert len(result) <= 5

    def test_api_failure_falls_back_to_defaults(self):
        self.analyzer._client.chat.completions.create.side_effect = Exception("API error")
        # _generate_feedback itself raises; analyze() catches it
        with pytest.raises(Exception):
            self.analyzer._generate_feedback(self._make_analysis())


# ---------------------------------------------------------------------------
# analyze — public interface
# ---------------------------------------------------------------------------


class TestAnalyze:
    def setup_method(self):
        self.analyzer = _make_analyzer()

    def _setup_full_mock(
        self,
        structure_json: str,
        coherence_json: str,
        clarity_json: str,
        feedback_json: str,
    ):
        """Configure sequential LLM responses for the 4 calls in analyze()."""
        responses = [structure_json, coherence_json, clarity_json, feedback_json]
        call_count = 0

        def side_effect(**kwargs):
            nonlocal call_count
            mock_choice = MagicMock()
            mock_choice.message.content = responses[call_count % len(responses)]
            mock_response = MagicMock()
            mock_response.choices = [mock_choice]
            call_count += 1
            return mock_response

        self.analyzer._client.chat.completions.create.side_effect = side_effect

    def test_accepts_string_transcription(self):
        self._setup_full_mock(
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 4}',
            '{"coherence_score": 80}',
            '{"clarity_score": 75}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        result = self.analyzer.analyze("This is a plain text transcription.")
        assert isinstance(result, dict)
        assert "score" in result

    def test_accepts_dict_transcription(self):
        self._setup_full_mock(
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 4}',
            '{"coherence_score": 80}',
            '{"clarity_score": 75}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        result = self.analyzer.analyze({"text": "Transcription from Whisper."})
        assert isinstance(result, dict)
        assert "score" in result

    def test_result_has_all_required_keys(self):
        self._setup_full_mock(
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 4}',
            '{"coherence_score": 80}',
            '{"clarity_score": 75}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        result = self.analyzer.analyze("text")
        required_keys = {
            "score",
            "has_introduction",
            "has_development",
            "has_conclusion",
            "thematic_segments",
            "coherence_score",
            "clarity_score",
            "recommendations",
        }
        assert required_keys.issubset(result.keys())

    def test_score_in_bounds(self):
        self._setup_full_mock(
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 4}',
            '{"coherence_score": 80}',
            '{"clarity_score": 75}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        result = self.analyzer.analyze("text")
        assert 0 <= result["score"] <= 100

    def test_structural_analysis_inconclusive_when_segments_lt_3(self):
        self._setup_full_mock(
            '{"has_introduction": false, "has_development": false, "has_conclusion": false, "thematic_segments": 2}',
            '{"coherence_score": 40}',
            '{"clarity_score": 35}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        result = self.analyzer.analyze("short text")
        assert result.get("structural_analysis_inconclusive") is True

    def test_no_inconclusive_flag_when_segments_gte_3(self):
        self._setup_full_mock(
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 4}',
            '{"coherence_score": 80}',
            '{"clarity_score": 75}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        result = self.analyzer.analyze("long well-structured text")
        assert result.get("structural_analysis_inconclusive") is not True

    def test_api_failure_returns_default_scores(self):
        self.analyzer._client.chat.completions.create.side_effect = Exception("API down")
        result = self.analyzer.analyze("some text")
        assert result["score"] == 50
        assert result["coherence_score"] == 50
        assert result["clarity_score"] == 50
        assert 3 <= len(result["recommendations"]) <= 5

    def test_api_failure_sets_inconclusive_flag(self):
        # Default structure has thematic_segments=0 → inconclusive
        self.analyzer._client.chat.completions.create.side_effect = Exception("API down")
        result = self.analyzer.analyze("some text")
        assert result.get("structural_analysis_inconclusive") is True

    def test_topic_passed_to_coherence_evaluation(self):
        self._setup_full_mock(
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 4}',
            '{"coherence_score": 85}',
            '{"clarity_score": 80}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        self.analyzer.analyze("text about AI", topic="artificial intelligence")
        # Second call is coherence — check topic appears in prompt
        calls = self.analyzer._client.chat.completions.create.call_args_list
        coherence_call = calls[1]
        prompt = coherence_call[1]["messages"][0]["content"]
        assert "artificial intelligence" in prompt

    def test_recommendations_count_between_3_and_5(self):
        self._setup_full_mock(
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 4}',
            '{"coherence_score": 80}',
            '{"clarity_score": 75}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        result = self.analyzer.analyze("text")
        assert 3 <= len(result["recommendations"]) <= 5

    def test_thematic_segments_zero_sets_inconclusive(self):
        self._setup_full_mock(
            '{"has_introduction": false, "has_development": false, "has_conclusion": false, "thematic_segments": 0}',
            '{"coherence_score": 20}',
            '{"clarity_score": 20}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        result = self.analyzer.analyze("very short text")
        assert result.get("structural_analysis_inconclusive") is True

    def test_thematic_segments_exactly_3_no_inconclusive(self):
        self._setup_full_mock(
            '{"has_introduction": true, "has_development": true, "has_conclusion": true, "thematic_segments": 3}',
            '{"coherence_score": 70}',
            '{"clarity_score": 70}',
            '{"recommendations": [{"aspect": "a", "text": "t1"}, {"aspect": "b", "text": "t2"}, {"aspect": "c", "text": "t3"}]}',
        )
        result = self.analyzer.analyze("text with exactly 3 segments")
        assert result.get("structural_analysis_inconclusive") is not True
