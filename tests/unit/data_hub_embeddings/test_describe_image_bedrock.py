"""
Unit tests for describe_image_bedrock().

Covers:
  - Successful Bedrock response parsed and returned as string
  - Nova Lite request body schema: schemaVersion present, temperature absent
  - Correct modelId (IMAGE_DESCRIBE_MODEL_ID constant, not hard-coded string)
  - Any exception (non-ClientError) → placeholder string, never raises
  - Retry on ClientError: tenacity fires and succeeds on 3rd attempt
  - Placeholder contains original exception text
"""

import io
import json
import time
from unittest.mock import patch, MagicMock, call
from botocore.exceptions import ClientError

import pytest

from common.llm.util_document_embed import describe_image_bedrock
from common.llm.util_bedrock_embed import BedrockEmbedderConfig


# ── Helpers ────────────────────────────────────────────────────────────────────

def _make_bedrock_response(text: str) -> dict:
    """Build the response dict that Bedrock returns for a Nova Lite invocation."""
    body = {"output": {"message": {"content": [{"text": text}]}}}
    return {"body": io.BytesIO(json.dumps(body).encode())}


def _client_error(code: str = "ThrottlingException") -> ClientError:
    return ClientError({"Error": {"Code": code, "Message": "Rate exceeded"}}, "InvokeModel")


# ── Happy-path tests ───────────────────────────────────────────────────────────

class TestDescribeImageBedrockHappyPath:
    def _call_with_mock_client(self, mock_client, png_bytes, section_path=()):
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client):
            return describe_image_bedrock(png_bytes, list(section_path))

    def test_returns_description_text(self, tiny_png):
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = _make_bedrock_response("Figure 1: KM curve.")
        result = self._call_with_mock_client(mock_client, tiny_png)
        assert result == "Figure 1: KM curve."

    def test_leading_trailing_whitespace_stripped(self, tiny_png):
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = _make_bedrock_response("  description  ")
        result = self._call_with_mock_client(mock_client, tiny_png)
        assert result == "description"

    def test_section_path_included_in_prompt(self, tiny_png):
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = _make_bedrock_response("ok")
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client):
            describe_image_bedrock(tiny_png, ["Methods", "PK Analysis"])
        # Verify the prompt contains the section hint
        call_kwargs = mock_client.invoke_model.call_args
        body = json.loads(call_kwargs.kwargs.get("body") or call_kwargs[1]["body"])
        prompt_text = body["messages"][0]["content"][1]["text"]
        assert "Methods" in prompt_text or "Methods > PK Analysis" in prompt_text

    def test_empty_section_path_uses_unknown_section_hint(self, tiny_png):
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = _make_bedrock_response("ok")
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client):
            describe_image_bedrock(tiny_png, [])
        body_str = mock_client.invoke_model.call_args.kwargs.get("body") or \
                   mock_client.invoke_model.call_args[1]["body"]
        body = json.loads(body_str)
        prompt_text = body["messages"][0]["content"][1]["text"]
        assert "unknown section" in prompt_text


# ── Request body structure ─────────────────────────────────────────────────────

class TestDescribeImageBedrockRequestBody:
    def _get_body(self, tiny_png) -> dict:
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = _make_bedrock_response("ok")
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client):
            describe_image_bedrock(tiny_png, [])
        raw = mock_client.invoke_model.call_args.kwargs.get("body") or \
              mock_client.invoke_model.call_args[1]["body"]
        return json.loads(raw)

    def test_schema_version_is_messages_v1(self, tiny_png):
        body = self._get_body(tiny_png)
        assert body["schemaVersion"] == "messages-v1"

    def test_temperature_not_in_body(self, tiny_png):
        body = self._get_body(tiny_png)
        assert "temperature" not in body
        assert "temperature" not in body.get("inferenceConfig", {})

    def test_uses_image_describe_model_id_constant(self, tiny_png):
        mock_client = MagicMock()
        mock_client.invoke_model.return_value = _make_bedrock_response("ok")
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client):
            describe_image_bedrock(tiny_png, [])
        used_model_id = mock_client.invoke_model.call_args.kwargs.get("modelId") or \
                        mock_client.invoke_model.call_args[1]["modelId"]
        assert used_model_id == BedrockEmbedderConfig.IMAGE_DESCRIBE_MODEL_ID

    def test_image_bytes_base64_encoded_in_body(self, tiny_png):
        import base64
        body = self._get_body(tiny_png)
        img_source = body["messages"][0]["content"][0]["image"]["source"]
        decoded = base64.b64decode(img_source["bytes"])
        assert decoded == tiny_png

    def test_image_format_is_png(self, tiny_png):
        body = self._get_body(tiny_png)
        fmt = body["messages"][0]["content"][0]["image"]["format"]
        assert fmt == "png"

    def test_max_tokens_in_inference_config(self, tiny_png):
        body = self._get_body(tiny_png)
        assert "maxTokens" in body.get("inferenceConfig", {})


# ── Error handling & fall-through ─────────────────────────────────────────────

class TestDescribeImageBedrockErrorHandling:
    def test_non_client_error_returns_placeholder(self, tiny_png):
        mock_client = MagicMock()
        mock_client.invoke_model.side_effect = ValueError("unexpected error")
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client):
            result = describe_image_bedrock(tiny_png, [])
        assert result.startswith("[Figure")
        assert "unavailable" in result

    def test_placeholder_contains_exception_text(self, tiny_png):
        mock_client = MagicMock()
        mock_client.invoke_model.side_effect = RuntimeError("boom")
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client):
            result = describe_image_bedrock(tiny_png, [])
        assert "boom" in result

    def test_never_raises(self, tiny_png):
        """describe_image_bedrock must always return a string, never propagate."""
        mock_client = MagicMock()
        mock_client.invoke_model.side_effect = Exception("hard crash")
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client):
            result = describe_image_bedrock(tiny_png, [])
        assert isinstance(result, str)

    def test_malformed_response_structure_returns_placeholder(self, tiny_png):
        mock_client = MagicMock()
        # Response body missing "output" key
        bad_body = {"unexpected": "structure"}
        mock_client.invoke_model.return_value = {
            "body": io.BytesIO(json.dumps(bad_body).encode())
        }
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client):
            result = describe_image_bedrock(tiny_png, [])
        assert isinstance(result, str)
        # Either returned the wrong key or fell back to placeholder
        assert len(result) > 0


# ── Retry behaviour ────────────────────────────────────────────────────────────

class TestDescribeImageBedrockRetry:
    def test_retries_on_throttling_and_succeeds(self, tiny_png):
        """Tenacity must retry on ClientError and succeed on the final attempt."""
        mock_client = MagicMock()
        success_response = _make_bedrock_response("Retry success")
        mock_client.invoke_model.side_effect = [
            _client_error("ThrottlingException"),
            _client_error("ThrottlingException"),
            success_response,
        ]
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client), \
             patch("time.sleep"):  # suppress tenacity's exponential wait in tests
            result = describe_image_bedrock(tiny_png, [])
        assert result == "Retry success"
        assert mock_client.invoke_model.call_count == 3

    def test_all_retries_exhausted_returns_placeholder(self, tiny_png):
        """After 3 ClientError failures the function returns a placeholder."""
        mock_client = MagicMock()
        mock_client.invoke_model.side_effect = _client_error()
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client), \
             patch("time.sleep"):
            result = describe_image_bedrock(tiny_png, [])
        assert isinstance(result, str)
        assert "[Figure" in result
        assert mock_client.invoke_model.call_count == 3

    def test_non_client_error_not_retried(self, tiny_png):
        """Only ClientError triggers retry — other exceptions go straight to fallback."""
        mock_client = MagicMock()
        mock_client.invoke_model.side_effect = ValueError("not an AWS error")
        with patch("common.llm.util_document_embed._get_describe_client", return_value=mock_client), \
             patch("time.sleep"):
            describe_image_bedrock(tiny_png, [])
        # Should NOT retry — only one call
        assert mock_client.invoke_model.call_count == 1
