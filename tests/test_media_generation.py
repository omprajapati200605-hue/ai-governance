import base64

from app import providers
from app.media_generation import requests_image, requests_voice


def test_media_intent_detection():
    assert requests_image("Generate an image of a spring campaign.")
    assert requests_image("Create a logo for our product.")
    assert not requests_image("Explain how image generation works.")
    assert not requests_image("Do not generate an image.")

    assert requests_voice("Generate a voice narration for the answer.")
    assert requests_voice("Generate text-to-speech for the answer.")
    assert requests_voice("Read the answer aloud.")
    assert not requests_voice("Explain how voice generation works.")
    assert not requests_voice("Explain text-to-speech.")
    assert not requests_voice("Do not generate audio.")


def test_generate_gemini_image_parses_interaction_output(monkeypatch):
    image = b"fake-png-content"
    payloads = []

    class Response:
        status_code = 200

        def json(self):
            return {
                "output_image": {
                    "data": base64.b64encode(image).decode("ascii"),
                    "mime_type": "image/png",
                }
            }

    def fake_post(url, **kwargs):
        payloads.append((url, kwargs))
        return Response()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-used")
    monkeypatch.setattr(providers.httpx, "post", fake_post)

    result = providers.generate_gemini_image("Generate a simple campaign icon.")

    assert result == {
        "data": base64.b64encode(image).decode("ascii"),
        "mime_type": "image/png",
        "filename": "generated-image.png",
    }
    assert payloads[0][0].endswith("/v1beta/interactions")
    assert payloads[0][1]["headers"]["x-goog-api-key"] == "test-key-not-used"
    assert payloads[0][1]["headers"]["Api-Revision"] == "2026-05-20"
    assert payloads[0][1]["json"]["model"] == providers.GEMINI_IMAGE_MODEL
    assert payloads[0][1]["json"]["response_format"] == {
        "type": "image",
        "image_size": "2K",
    }


def test_generate_gemini_speech_parses_audio_steps(monkeypatch):
    audio = b"fake-wav-content"
    payloads = []

    class Response:
        status_code = 200

        def json(self):
            return {
                "steps": [{
                    "type": "model_output",
                    "content": [{
                        "type": "audio",
                        "data": base64.b64encode(audio).decode("ascii"),
                    }],
                }]
            }

    def fake_post(url, **kwargs):
        payloads.append((url, kwargs))
        return Response()

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-used")
    monkeypatch.setattr(providers.httpx, "post", fake_post)

    result = providers.generate_gemini_speech("A short answer.")

    assert result == {
        "data": base64.b64encode(audio).decode("ascii"),
        "mime_type": "audio/wav",
        "filename": "generated-voice.wav",
    }
    assert payloads[0][1]["json"]["model"] == providers.GEMINI_TTS_MODEL
    assert payloads[0][1]["json"]["response_format"] == {"type": "audio"}
    assert payloads[0][1]["json"]["generation_config"]["speech_config"] == [
        {"voice": "Kore"}
    ]
