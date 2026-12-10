import json
from unittest.mock import AsyncMock, patch
import uuid

import pytest
from app.main import app
from app.services.call import AudioStreamBufferService, call_session_manager
from app.services.call.billing_service import AuthenticatedCallUser, CallChargeResult
from fastapi.testclient import TestClient
from packages.ai.providers.llm.mock_llm import MockLLMProvider
from packages.ai.providers.stt.mock_stt import MockSTTProvider
from packages.ai.providers.tts.mock_tts import MockTTSProvider

client = TestClient(app)


@pytest.mark.asyncio
async def test_audio_stream_buffer_collects_chunks():
    service = AudioStreamBufferService()
    chunk = b"\x00\x01\x02\x03\x04"
    result = await service.handle_incoming_audio_chunk("sess_1", chunk)
    assert result["status"] == "audio_received"
    assert result["bytes_len"] == 5
    assert "emotion_detected" not in result

    buf = service.get_or_create_buffer("sess_1")
    assert buf.total_bytes == 5
    assert buf.get_full_audio() == chunk


def test_call_websocket_lifecycle(monkeypatch):
    mock_user = AuthenticatedCallUser(
        user_id=uuid.uuid4(),
        display_name="Test User",
        coin_balance=10,
    )
    mock_charge = CallChargeResult(
        success=True,
        coin_balance=9,
        coins_debited=1,
        minute_index=1,
        invoice_code="EVA-CALL-TEST-001",
    )
    monkeypatch.setattr(call_session_manager.orchestrator, "llm_provider", MockLLMProvider())
    monkeypatch.setattr(call_session_manager.stt_coordinator, "_provider_getter", lambda: MockSTTProvider())
    with (
        patch("app.services.call.session_manager.TTSFactory.get_provider", return_value=MockTTSProvider()),
        patch("app.services.call.session_manager.CallBillingService.resolve_authenticated_user", new=AsyncMock(return_value=mock_user)),
        patch("app.services.call.session_manager.CallBillingService.charge_call_minute", new=AsyncMock(return_value=mock_charge)),
        patch("app.services.call.session_manager.CallBillingService.get_user_coin_balance", new=AsyncMock(return_value=9)),
        client.websocket_connect("/api/v1/call/ws/test_session_999?token=test_token") as websocket,
    ):
        # 1. Server sends call_connected event
        connected_data = websocket.receive_json()
        assert connected_data["type"] == "call_connected"
        assert connected_data["session_id"] == "test_session_999"

        # 2. Client sends start_call
        websocket.send_json({"type": "start_call"})
        started_data = websocket.receive_json()
        assert started_data["type"] == "call_started"

        # 3. Client sends binary audio stream
        websocket.send_bytes(b"\x11\x22\x33\x44\x55")

        # 4. Client sends ping (drain any async stt.* events triggered by audio frame)
        websocket.send_json({"type": "ping"})
        pong_data = websocket.receive_json()
        for _ in range(5):
            if pong_data.get("type") == "pong":
                break
            pong_data = websocket.receive_json()
        assert pong_data["type"] == "pong"

        # 5. Client sends user_transcript (uses Mock LLM / Ollama fallback in test)
        websocket.send_json({"type": "user_transcript", "text": "Halo Eva, selamat pagi!"})
        thinking_data = None
        for _ in range(8):
            evt = websocket.receive_json()
            if evt.get("type") in ("ai_thinking", "ai.thinking"):
                thinking_data = evt
                break
        assert thinking_data is not None
        assert thinking_data["type"] in ("ai_thinking", "ai.thinking")

        # 6. Receive AI transcript / binary TTS audio or finished signal
        received_types = []
        for _ in range(5):
            try:
                msg = websocket.receive()
                if "bytes" in msg and msg["bytes"]:
                    received_types.append("binary_audio")
                elif "text" in msg and msg["text"]:
                    data = json.loads(msg["text"])
                    received_types.append(data.get("type"))
                    if data.get("type") in ("ai.speech_finished", "ai_speech_finished"):
                        break
            except Exception:
                break

        # 7. Client sends end_call
        websocket.send_json({"type": "end_call"})


def test_call_websocket_authenticated_mobile_flow():
    """Validates mobile WebSocket connection with JWT token and voice_mode query params."""
    with TestClient(app) as local_client:
        login_res = local_client.post(
            "/api/v1/auth/login",
            json={"email": "samsul@gmail.com", "password": "password123"},
        )
        assert login_res.status_code == 200
        token = login_res.json()["access_token"]

        mock_charge = CallChargeResult(
            success=True,
            coin_balance=9,
            coins_debited=1,
            minute_index=1,
            invoice_code="EVA-CALL-TEST-002",
        )
        with (
            patch("app.services.call.session_manager.CallBillingService.charge_call_minute", new=AsyncMock(return_value=mock_charge)),
            patch("app.services.call.session_manager.CallBillingService.get_user_coin_balance", new=AsyncMock(return_value=9)),
            local_client.websocket_connect(
                f"/api/v1/call/ws/test_mobile_auth_session?token={token}&voice_mode=supportive"
            ) as websocket,
        ):
            connected = websocket.receive_json()
            assert connected["type"] == "call_connected"
            assert connected["session_id"] == "test_mobile_auth_session"

            websocket.send_json({"type": "start_call", "voice_mode": "supportive"})
            started = websocket.receive_json()
            assert started["type"] == "call_started"
            assert started["billing"]["current_minute"] == 1

            websocket.send_json({"type": "ping"})
            pong = websocket.receive_json()
            assert pong["type"] == "pong"

            websocket.send_json({"type": "end_call"})


def test_call_websocket_crisis_escalation_continues_with_dynamic_llm(monkeypatch):
    """Crisis turn emits ai.crisis_escalation, streams dynamic LLM, and keeps call open for follow-up turns."""
    mock_user = AuthenticatedCallUser(
        user_id=uuid.uuid4(),
        display_name="Crisis Tester",
        coin_balance=5,
    )
    mock_charge = CallChargeResult(
        success=True,
        coin_balance=4,
        coins_debited=1,
        minute_index=1,
        invoice_code="EVA-CALL-CRISIS-001",
    )
    monkeypatch.setattr(call_session_manager.orchestrator, "llm_provider", MockLLMProvider())
    monkeypatch.setattr(call_session_manager.stt_coordinator, "_provider_getter", lambda: MockSTTProvider())

    with (
        patch("app.services.call.session_manager.TTSFactory.get_provider", return_value=MockTTSProvider()),
        patch("app.services.call.session_manager.CallBillingService.resolve_authenticated_user", new=AsyncMock(return_value=mock_user)),
        patch("app.services.call.session_manager.CallBillingService.charge_call_minute", new=AsyncMock(return_value=mock_charge)),
        patch("app.services.call.session_manager.CallBillingService.get_user_coin_balance", new=AsyncMock(return_value=4)),
        client.websocket_connect("/api/v1/call/ws/test_crisis_ws_1?token=test_token&privacy_mode=local_private") as websocket,
    ):
        assert websocket.receive_json()["type"] == "call_connected"
        websocket.send_json({"type": "start_call", "voice_mode": "mode_2"})
        assert websocket.receive_json()["type"] == "call_started"

        websocket.send_json({"type": "user_transcript", "text": "Aku mau bunuh diri malam ini."})

        seen_types = []
        crisis_evt = None
        transcript_parts = []
        for _ in range(15):
            msg = websocket.receive()
            if "text" in msg and msg["text"]:
                data = json.loads(msg["text"])
                evt_type = data.get("type")
                seen_types.append(evt_type)
                if evt_type == "ai.crisis_escalation":
                    crisis_evt = data
                elif evt_type == "ai.transcript_chunk":
                    transcript_parts.append(data.get("text", ""))
                elif evt_type in ("ai.speech_finished", "ai_speech_finished"):
                    break

        assert crisis_evt is not None
        assert crisis_evt["risk_level"] == "critical"
        assert "119" in crisis_evt["hotline"]
        assert "".join(transcript_parts).strip() != ""

        # Session must remain open and keep is_crisis_session=True on follow-up turn
        session = call_session_manager.get_session("test_crisis_ws_1")
        assert session is not None
        assert session.is_crisis_session is True

        websocket.send_json({
            "type": "playback.finished",
            "call_id": "test_crisis_ws_1",
            "assistant_turn_id": 1,
        })
        websocket.send_json({"type": "user_transcript", "text": "Aku masih gemetar sekarang."})
        followup_finished = False
        for _ in range(15):
            msg = websocket.receive()
            if "text" in msg and msg["text"]:
                data = json.loads(msg["text"])
                if data.get("type") in ("ai.speech_finished", "ai_speech_finished"):
                    followup_finished = True
                    break
        assert followup_finished is True
        assert session.latest_orchestration_turn is not None
        assert "MODE DARURAT LANJUTAN" in session.latest_orchestration_turn.final_system_prompt

        websocket.send_json({"type": "end_call"})


def test_call_websocket_recovers_aggregator_after_pipeline_error(monkeypatch):
    """If an AI pipeline error occurs on turn 1, aggregator resets so turn 2 still runs."""
    mock_user = AuthenticatedCallUser(
        user_id=uuid.uuid4(),
        display_name="Recovery Tester",
        coin_balance=5,
    )
    mock_charge = CallChargeResult(
        success=True,
        coin_balance=4,
        coins_debited=1,
        minute_index=1,
        invoice_code="EVA-CALL-RECOVERY-001",
    )

    class FlakyOnceOrchestrator:
        def __init__(self):
            self.calls = 0
            self.delegate = call_session_manager.orchestrator

        async def prepare_turn(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("transient orchestrator failure")
            return await self.delegate.prepare_turn(**kwargs)

    flaky_orch = FlakyOnceOrchestrator()
    monkeypatch.setattr(call_session_manager.orchestrator, "llm_provider", MockLLMProvider())
    monkeypatch.setattr(call_session_manager, "orchestrator", flaky_orch)
    monkeypatch.setattr(call_session_manager.stt_coordinator, "_provider_getter", lambda: MockSTTProvider())

    with (
        patch("app.services.call.session_manager.TTSFactory.get_provider", return_value=MockTTSProvider()),
        patch("app.services.call.session_manager.CallBillingService.resolve_authenticated_user", new=AsyncMock(return_value=mock_user)),
        patch("app.services.call.session_manager.CallBillingService.charge_call_minute", new=AsyncMock(return_value=mock_charge)),
        patch("app.services.call.session_manager.CallBillingService.get_user_coin_balance", new=AsyncMock(return_value=4)),
        client.websocket_connect("/api/v1/call/ws/test_recovery_ws_1?token=test_token&privacy_mode=local_private") as websocket,
    ):
        assert websocket.receive_json()["type"] == "call_connected"
        websocket.send_json({"type": "start_call", "voice_mode": "mode_2"})
        assert websocket.receive_json()["type"] == "call_started"

        # Turn 1 errors inside orchestrator -> backend must recover state & reset aggregator
        websocket.send_json({"type": "user_transcript", "text": "Tes giliran pertama error"})
        seen_error = False
        seen_listening_sync = False
        for _ in range(10):
            data = websocket.receive_json()
            if data.get("type") == "error":
                seen_error = True
            elif data.get("type") == "call.sync_state" and data.get("state") == "listening":
                seen_listening_sync = True
                break

        assert seen_error is True
        assert seen_listening_sync is True
        session = call_session_manager.get_session("test_recovery_ws_1")
        assert session is not None
        assert session.aggregator.is_committed is False

        # Turn 2 must succeed cleanly instead of getting ignored
        websocket.send_json({"type": "user_transcript", "text": "Tes giliran kedua berhasil"})
        turn2_finished = False
        for _ in range(15):
            msg = websocket.receive()
            if "text" in msg and msg["text"]:
                data = json.loads(msg["text"])
                if data.get("type") in ("ai.speech_finished", "ai_speech_finished"):
                    turn2_finished = True
                    break

        assert turn2_finished is True
        assert flaky_orch.calls == 2
        websocket.send_json({"type": "end_call"})
