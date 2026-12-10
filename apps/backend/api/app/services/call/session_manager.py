import asyncio
import base64
from datetime import UTC, date, datetime, timedelta
import json
import logging
import re
import time
from typing import Any
import uuid

from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import desc, select
from sqlalchemy.orm import selectinload

from ai.services.dass_extraction_service import DASSExtractionService
from app.core.call_config import call_config
from app.core.prompt_templates import EVA_SYSTEM_PROMPT
from app.core.security import decode_access_token
from app.core.tz import get_wib_now, get_wib_today
from app.db.session import AsyncSessionLocal
from app.models.conversation import Conversation, ConversationSummary, Message
from app.models.dass import DASSAssessment
from app.models.diary import DiaryEntry
from app.models.enums import MessageType
from app.models.user import User
from app.services.call.billing_service import CallBillingService
from app.services.call.emotion_coordinator import CallEmotionCoordinator, call_emotion_coordinator
from app.services.call.persistence import CallPersistenceService
from app.services.call.stream_buffer import audio_buffer_service
from app.services.call.stt_coordinator import CallSTTCoordinator, call_stt_coordinator
from app.services.call.synthesis_service import (
    CallSynthesisService,
    aggregate_turn_scores,
    scores_to_ui_breakdown,
)
from app.services.call.turn_aggregator import TurnAggregator
from app.services.dass import DASSService
from app.services.diary import DiaryGeneratorService
from app.services.emotion import EmotionAnalyzerService, MLEmotionDetectorService
from packages.ai.factories.llm_factory import LLMFactory
from packages.ai.factories.tts_factory import TTSFactory
from packages.ai.interfaces.llm import LLMMessage
from packages.ai.orchestration.orchestrator import AIOrchestrator, OrchestratedTurnResult
from packages.ai.providers.tts.elevenlabs_ttd_provider import ElevenLabsTTDProvider, ElevenLabsTTDSession
from packages.ai.utils.emotion_style_mapper import (
    map_emotion_to_delivery_style,
    resolve_dynamic_voice_style,
    strip_audio_tags,
)
from packages.ai.utils.sentence_chunker import LatencyAwareSentenceChunker, SpeechChunk
from packages.ai.utils.tts_text_normalizer import sanitize_text_for_tts
from packages.ai.utils.voice_character_modes import (
    DEFAULT_VOICE_MODE,
    get_voice_character_mode,
)
from packages.shared.config import settings
from shared.domain_types import (
    EmotionDetectionResult,
    EmotionWindowStatus,
    TemporalEmotionSnapshot,
)


logger = logging.getLogger(__name__)


def _safe_text_log(text: str) -> str:
    """Redact raw transcript contents in production logs to enforce privacy invariants."""
    if settings.APP_ENV.lower() == "production":
        return f"<redacted len={len(text)}>"
    preview = text[:40] + ("..." if len(text) > 40 else "")
    return f"len={len(text)} preview='{preview}'"


class CallSession:
    def __init__(
        self,
        session_id: str,
        websocket: WebSocket,
        auth_token: str | None = None,
        voice_mode: str | None = None,
        privacy_mode: str | None = None,
    ) -> None:
        self.session_id = session_id
        self.websocket = websocket
        self.auth_token = auth_token
        self.voice_mode: str = voice_mode or DEFAULT_VOICE_MODE
        self.privacy_mode: str | None = (privacy_mode or "").strip().lower() or None
        self.emotion_generation_token: str | None = None
        self.stt_generation_token: str | None = None
        self.latest_emotion_snapshot: TemporalEmotionSnapshot | None = None
        self.state: str = "idle"  # idle | listening | user_speaking | ai_thinking | ai_speaking | interrupted
        self.is_muted: bool = False
        self.stt_sequence: int = 0
        self.db_conversation_id: Any | None = None
        self.db_voice_session_id: uuid.UUID | None = None
        self.user_id: Any | None = None
        self.user_name: str | None = None
        self.crisis_event_recorded: bool = False
        self.is_history_loaded: bool = False
        self.conversation_history: list[LLMMessage] = [
            LLMMessage(role="system", content=EVA_SYSTEM_PROMPT)
        ]
        self.current_task_id: int = 0
        self.assistant_turn_id: int = 0
        self.cancelled_assistant_turn_ids: set[int] = set()
        self._current_ai_task: asyncio.Task[Any] | None = None
        self._active_ttd_session: ElevenLabsTTDSession | None = None
        self._endpoint_timer_task: asyncio.Task[Any] | None = None
        self._billing_task: asyncio.Task[Any] | None = None
        self._billing_lock: asyncio.Lock = asyncio.Lock()
        self.billed_minutes: int = 0
        self.latest_coin_balance: int = 0
        self.billing_started: bool = False
        self.billing_terminated: bool = False
        self.is_crisis_session: bool = False
        self.finalization_event: asyncio.Event = asyncio.Event()
        self.aggregator = TurnAggregator(call_id=session_id, initial_turn_id=1)
        self.thesis_metrics_log: list[dict[str, Any]] = []
        self.latest_orchestration_turn: OrchestratedTurnResult | None = None
        self.dass_scores: dict[str, int] | None = None
        self.structured_persisted_context: list[dict[str, Any]] = []
        self.context_acknowledged: bool = False
        self.turn_score_history: list[dict[str, float]] = []

    def cancel_active_ai_task(self) -> None:
        if self._current_ai_task and not self._current_ai_task.done():
            current = asyncio.current_task()
            if current != self._current_ai_task:
                logger.info(f"⚡ [BARGE-IN CANCEL] Session {self.session_id}: Cancelling active AI task {self.current_task_id}")
                self._current_ai_task.cancel()
            self._current_ai_task = None
        if self._active_ttd_session:
            asyncio.create_task(self._active_ttd_session.close())
            self._active_ttd_session = None
        self.cancel_endpoint_timer()
        if self.assistant_turn_id > 0:
            self.cancelled_assistant_turn_ids.add(self.assistant_turn_id)

    def cancel_endpoint_timer(self) -> None:
        if self._endpoint_timer_task and not self._endpoint_timer_task.done():
            current = asyncio.current_task()
            if current != self._endpoint_timer_task:
                self._endpoint_timer_task.cancel()
            self._endpoint_timer_task = None

    def cancel_billing_task(self) -> None:
        if self._billing_task and not self._billing_task.done():
            current = asyncio.current_task()
            if current != self._billing_task:
                self._billing_task.cancel()
            self._billing_task = None


class CallSessionManager:
    """Session Manager for real-time WebSocket AI phone calls with conversation history & dynamic AI emotion analysis."""

    def __init__(
        self,
        emotion_coordinator: CallEmotionCoordinator | None = None,
        stt_coordinator: CallSTTCoordinator | None = None,
    ) -> None:
        self._active_sessions: dict[str, CallSession] = {}
        self.orchestrator = AIOrchestrator()
        self.synthesis_service = CallSynthesisService()
        self.emotion_coordinator: CallEmotionCoordinator = emotion_coordinator or call_emotion_coordinator
        self.stt_coordinator: CallSTTCoordinator = stt_coordinator or call_stt_coordinator
        self.emotion_coordinator.set_snapshot_callback(self._on_emotion_snapshot_updated)

    def register_session(
        self,
        session_id: str,
        websocket: WebSocket,
        auth_token: str | None = None,
        voice_mode: str | None = None,
        privacy_mode: str | None = None,
    ) -> CallSession:
        session = CallSession(
            session_id=session_id,
            websocket=websocket,
            auth_token=auth_token,
            voice_mode=voice_mode,
            privacy_mode=privacy_mode,
        )
        session.stt_generation_token = self.stt_coordinator.register_session(
            session_id,
            privacy_mode=session.privacy_mode,
            on_partial=self._on_backend_stt_partial,
            on_committed=self._on_backend_stt_committed,
            on_status=self._on_backend_stt_status,
            on_error=self._on_backend_stt_error,
        )
        if settings.EMOTION_STREAMING_ENABLED:
            self.emotion_coordinator.set_snapshot_callback(self._on_emotion_snapshot_updated)
            session.emotion_generation_token = self.emotion_coordinator.register_session(
                session_id,
                privacy_mode=session.privacy_mode,
            )
        self._active_sessions[session_id] = session
        logger.info(
            f"Registered call session {session_id} (Voice Mode: {session.voice_mode}, "
            f"Privacy: {session.privacy_mode or 'legacy'}, EmotionStreaming: {settings.EMOTION_STREAMING_ENABLED})"
        )
        return session

    def unregister_session(self, session_id: str) -> None:
        self.stt_coordinator.cleanup_session_nowait(session_id)
        self.emotion_coordinator.cleanup_session(session_id)
        if session_id in self._active_sessions:
            session = self._active_sessions[session_id]
            session.finalization_event.set()
            session.cancel_billing_task()
            session.cancel_active_ai_task()
            session.cancel_endpoint_timer()

            # Launch background sync for Today's Diary & DASS-21 ONLY for non-private sessions
            if (
                not CallPersistenceService.is_private_session(session)
                and session.conversation_history
                and len(session.conversation_history) > 1
            ):
                logger.info(f"🔌 [DISCONNECT DIARY SYNC START] Session {session_id}: Generating today's diary entry via DeepSeek LLM...")
                asyncio.create_task(self._sync_today_diary(session))
                logger.info(f"📊 [DISCONNECT DASS SYNC START] Session {session_id}: Extracting today's DASS-21 assessment...")
                asyncio.create_task(self._sync_today_dass(session))

            del self._active_sessions[session_id]
            logger.info(f"Unregistered call session {session_id}")

    def get_session(self, session_id: str) -> CallSession | None:
        return self._active_sessions.get(session_id)

    async def handle_connection(
        self,
        websocket: WebSocket,
        session_id: str,
        token: str | None = None,
        voice_mode: str | None = None,
        privacy_mode: str | None = None,
    ) -> None:
        """Handle entire bi-directional WebSocket connection lifecycle for AI Phone Call sessions."""
        await websocket.accept()
        auth_user = await CallBillingService.resolve_authenticated_user(token)
        if auth_user is None:
            logger.warning(f"🔒 [WS AUTH REJECTED] Session {session_id}: invalid or missing token")
            await websocket.send_json({
                "type": "call.auth_error",
                "code": "AUTH_REQUIRED",
                "message": "Sesi login tidak valid untuk memulai telepon AI.",
            })
            await websocket.close(code=1008)
            return

        session = self.register_session(
            session_id,
            websocket,
            auth_token=token,
            voice_mode=voice_mode,
            privacy_mode=privacy_mode,
        )
        session.user_id = auth_user.user_id
        session.user_name = auth_user.display_name
        session.latest_coin_balance = auth_user.coin_balance
        logger.info(f"🔌 [WEBSOCKET CONNECTED] Session: {session_id} (Voice Mode: {session.voice_mode})")

        try:
            # Pre-load previous conversation history from DB (no-op in local_private / incognito modes)
            await self.load_conversation_history(session)

            # Notify client connection accepted
            await websocket.send_json({
                "type": "call_connected",
                "session_id": session_id,
                "protocol_version": 1,
                "privacy_mode_active": session.privacy_mode or "legacy",
                "context_supported": True,
                "message": "Connected to Eva AI Phone Service",
            })

            while True:
                message = await websocket.receive()
                if "bytes" in message and message["bytes"]:
                    audio_bytes = message["bytes"]
                    if session.state in ("listening", "user_speaking") and not session.is_muted:
                        # Non-blocking parallel in-memory fan-out with strict fault isolation
                        try:
                            self.stt_coordinator.ingest_pcm_chunk(session_id, audio_bytes)
                        except Exception as stt_err:
                            logger.warning(
                                "[STT FAN-OUT ERROR] session=%s err=%s",
                                session_id,
                                type(stt_err).__name__,
                            )

                        if settings.EMOTION_STREAMING_ENABLED:
                            try:
                                self.emotion_coordinator.ingest_pcm_chunk(
                                    session_id,
                                    audio_bytes,
                                    user_turn_id=session.aggregator.user_turn_id,
                                )
                            except Exception as emo_err:
                                logger.warning(
                                    "[EMOTION FAN-OUT ERROR] session=%s err=%s",
                                    session_id,
                                    type(emo_err).__name__,
                                )
                        else:
                            await audio_buffer_service.handle_incoming_audio_chunk(session_id, audio_bytes)

                elif "text" in message and message["text"]:
                    try:
                        payload = json.loads(message["text"])
                        event_type = payload.get("type")

                        if event_type == "end_call":
                            duration_sec = payload.get("duration_seconds")
                            logger.info(f"🛑 [CALL ENDED BY USER] Session {session_id}, Duration: {duration_sec}s")
                            await self.stt_coordinator.pause_session(session_id, reason="end_call")
                            if settings.EMOTION_STREAMING_ENABLED:
                                await self.emotion_coordinator.drain_and_build_artifact(
                                    session_id,
                                    user_turn_id=session.aggregator.user_turn_id,
                                )
                            if not CallPersistenceService.is_private_session(session):
                                await self.update_session_end(session_id, duration_seconds=duration_sec)
                            break

                        await self.handle_event(session, payload)
                        if session.billing_terminated and not session.billing_started:
                            break

                    except json.JSONDecodeError:
                        logger.warning(f"⚠️ [INVALID JSON] Session {session_id}: Received malformed JSON")

        except WebSocketDisconnect:
            logger.info(f"🔌 [WEBSOCKET DISCONNECTED] Session {session_id}")
        except Exception as e:
            logger.error(f"❌ [WEBSOCKET ERROR] Session {session_id}: {e}")
        finally:
            if not CallPersistenceService.is_private_session(session):
                try:
                    await self.update_session_end(session_id)
                except Exception as close_err:
                    logger.warning(f"⚠️ [SESSION CLOSE CLEANUP ERROR] Session {session_id}: {close_err}")
            await self.stt_coordinator.cleanup_session(session_id)
            self.unregister_session(session_id)
            audio_buffer_service.clear_session(session_id)

    async def load_conversation_history(self, session: CallSession) -> None:
        await CallPersistenceService.load_conversation_history(session)

    async def _save_message_to_db(
        self,
        session: CallSession,
        role: str,
        content: str,
        analysis_result: dict[str, Any] | None = None,
    ) -> None:
        await CallPersistenceService.save_message(session, role, content, analysis_result=analysis_result)

    async def update_session_end(self, session_id: str, duration_seconds: int | None = None) -> None:
        session = self.get_session(session_id)
        if session and (session.db_conversation_id or session.db_voice_session_id):
            await CallPersistenceService.update_session_end(
                session.db_conversation_id,
                duration_seconds,
                db_voice_session_id=session.db_voice_session_id,
            )

    async def _sync_today_diary(self, session: CallSession) -> None:
        await CallPersistenceService.sync_today_diary(session)

    async def _sync_today_dass(self, session: CallSession) -> None:
        await CallPersistenceService.sync_today_dass(session)

    async def _safe_send_json(self, session: CallSession, payload: dict[str, Any]) -> None:
        try:
            await session.websocket.send_json(payload)
        except Exception as err:
            logger.debug(
                "[WS SEND SKIPPED] session=%s type=%s err=%s",
                session.session_id,
                payload.get("type"),
                type(err).__name__,
            )

    async def _on_backend_stt_partial(self, session_id: str, stt_session_id: int, text: str) -> None:
        session = self.get_session(session_id)
        if session is None or session.is_muted or session.state not in ("listening", "user_speaking"):
            return
        if session.aggregator.is_committed:
            return
        clean = text.strip()
        if not clean:
            return

        session.stt_sequence += 1
        user_turn_id = session.aggregator.user_turn_id
        await self._safe_send_json(
            session,
            {
                "type": "stt.partial",
                "call_id": session_id,
                "user_turn_id": user_turn_id,
                "stt_session_id": stt_session_id,
                "sequence": session.stt_sequence,
                "text": clean,
            },
        )
        await self._handle_stt_partial(
            session,
            {
                "text": clean,
                "user_turn_id": user_turn_id,
                "stt_session_id": stt_session_id,
            },
        )

    async def _on_backend_stt_committed(self, session_id: str, stt_session_id: int, text: str) -> None:
        session = self.get_session(session_id)
        if session is None or session.state not in ("listening", "user_speaking"):
            return
        if session.aggregator.is_committed:
            return
        clean = text.strip()
        if not clean:
            return

        session.stt_sequence += 1
        user_turn_id = session.aggregator.user_turn_id
        await self._safe_send_json(
            session,
            {
                "type": "stt.final_segment",
                "call_id": session_id,
                "user_turn_id": user_turn_id,
                "stt_session_id": stt_session_id,
                "sequence": session.stt_sequence,
                "text": clean,
            },
        )
        await self._handle_stt_final_segment(
            session,
            {
                "text": clean,
                "user_turn_id": user_turn_id,
                "stt_session_id": stt_session_id,
            },
        )

    async def _on_backend_stt_status(self, session_id: str, stt_session_id: int, status: str) -> None:
        session = self.get_session(session_id)
        if session is None:
            return
        user_turn_id = session.aggregator.user_turn_id
        await self._safe_send_json(
            session,
            {
                "type": "stt.status",
                "call_id": session_id,
                "user_turn_id": user_turn_id,
                "stt_session_id": stt_session_id,
                "status": status,
            },
        )
        if not session.aggregator.is_committed and session.state in ("listening", "user_speaking"):
            session.aggregator.update_stt_status(status, stt_session_id)

    async def _on_backend_stt_error(self, session_id: str, stt_session_id: int, error_code: str) -> None:
        session = self.get_session(session_id)
        if session is None:
            return
        await self._safe_send_json(
            session,
            {
                "type": "stt.status",
                "call_id": session_id,
                "user_turn_id": session.aggregator.user_turn_id,
                "stt_session_id": stt_session_id,
                "status": f"error_{error_code}",
            },
        )

    def _on_emotion_snapshot_updated(self, session_id: str, snapshot: TemporalEmotionSnapshot) -> None:
        session = self.get_session(session_id)
        if session is None:
            return
        session.latest_emotion_snapshot = snapshot
        has_scores = (
            snapshot.status in (EmotionWindowStatus.READY, EmotionWindowStatus.PARTIAL)
            and bool(snapshot.scores)
            and snapshot.primary_emotion is not None
        )
        breakdown = [
            {"name": name, "percent": round(float(score), 4)}
            for name, score in (snapshot.scores or {}).items()
        ]
        payload: dict[str, Any] = {
            "type": "emotion_result",
            "session_id": session_id,
            "status": snapshot.status.value,
            "source": snapshot.source.value,
            "primary_emotion": snapshot.primary_emotion if has_scores else None,
            "confidence": round(float(snapshot.confidence), 4) if has_scores and snapshot.confidence is not None else None,
            "emotions_breakdown": breakdown if has_scores else [],
            "segment_count": snapshot.segment_count,
        }
        try:
            asyncio.create_task(self._safe_send_json(session, payload))
        except RuntimeError:
            pass

    # --------------------------------------------------------------------------
    # Hybrid Half-Duplex WebSocket Event Handlers
    # --------------------------------------------------------------------------

    async def handle_event(self, session: CallSession, payload: dict[str, Any]) -> None:
        """Central event dispatcher for Hybrid Half-Duplex WebSocket protocol."""
        event_type = payload.get("type")

        if session.billing_terminated and event_type in (
            "stt.partial",
            "stt.final_segment",
            "user.force_commit",
            "user_transcript",
        ):
            logger.info(f"🛑 [BILLING TERMINATED IGNORE] Session {session.session_id}: ignoring {event_type}")
            return

        if event_type == "stt.partial":
            await self._handle_stt_partial(session, payload)
        elif event_type == "stt.final_segment":
            await self._handle_stt_final_segment(session, payload)
        elif event_type == "stt.status":
            await self._handle_stt_status(session, payload)
        elif event_type == "assistant.interrupt":
            await self._handle_assistant_interrupt(session, payload)
        elif event_type == "playback.finished":
            await self._handle_playback_finished(session, payload)
        elif event_type == "user.force_commit":
            await self._handle_force_commit(session, payload)
        elif event_type == "call.sync":
            await self._handle_call_sync(session, payload)
        elif event_type == "audio.boundary":
            reason = str(payload.get("reason") or "client_boundary").strip().lower()
            if reason == "mute":
                session.is_muted = True
                await self.stt_coordinator.pause_session(session.session_id, reason="mute")
            elif reason == "unmute":
                session.is_muted = False
                if session.state in ("listening", "user_speaking"):
                    self.stt_coordinator.resume_session(session.session_id)
            if settings.EMOTION_STREAMING_ENABLED:
                self.emotion_coordinator.flush_boundary(
                    session.session_id,
                    user_turn_id=session.aggregator.user_turn_id,
                    reason=reason,
                    advance_epoch=True,
                )
        # Backward compatibility events
        elif event_type == "start_call":
            await self._handle_start_call(session, payload)
        elif event_type == "user_transcript":
            user_text = payload.get("text", "")
            logger.info(
                f"💬 [LEGACY USER TRANSCRIPT] Session {session.session_id}: {_safe_text_log(user_text)}"
            )
            await self.handle_user_transcript(session, user_text)
        elif event_type == "user_interrupted":
            logger.info(f"⚡ [LEGACY USER INTERRUPTED] Session {session.session_id}")
            await self._handle_assistant_interrupt(session, {"assistant_turn_id": session.assistant_turn_id})
        elif event_type == "client_context_v1":
            await self._handle_client_context(session, payload)
        elif event_type == "session_finalize_v1":
            await self._handle_session_finalize(session, payload)
        elif event_type == "session_artifacts_ack_v1":
            await self._handle_session_artifacts_ack(session, payload)
        elif event_type == "ping":
            await session.websocket.send_json({"type": "pong"})

    async def _handle_client_context(self, session: CallSession, payload: dict[str, Any]) -> None:
        """Handle incoming bounded selective long-term memory context from mobile client."""
        request_id = str(payload.get("context_request_id") or uuid.uuid4())
        items = payload.get("items") or []
        if not isinstance(items, list):
            items = []

        if session.privacy_mode == "incognito":
            logger.info(
                f"🕶️ [CONTEXT REJECTED] Session {session.session_id}: Incognito mode active."
            )
            await self._safe_send_json(
                session,
                {
                    "type": "context_ack_v1",
                    "context_request_id": request_id,
                    "accepted_count": 0,
                    "rejected_count": len(items),
                    "rejection_reasons": ["incognito_mode_active"] if items else [],
                },
            )
            return

        allowed_categories = {
            "psychological_complaint",
            "emotional_trigger",
            "coping_strategy",
            "professional_diagnosis",
            "social_support",
            "interaction_preference",
        }

        valid_items: list[dict[str, Any]] = []
        rejection_reasons: list[str] = []

        for idx, item in enumerate(items):
            if idx >= 5:
                rejection_reasons.append(f"item_{idx}_dropped_max_limit_exceeded")
                continue
            if not isinstance(item, dict):
                rejection_reasons.append(f"item_{idx}_invalid_shape")
                continue

            category = item.get("category")
            text = str(item.get("text", "")).strip()

            if category not in allowed_categories:
                rejection_reasons.append(f"item_{idx}_invalid_category_{category}")
                continue
            if not text:
                rejection_reasons.append(f"item_{idx}_empty_text")
                continue
            if len(text) > 500:
                rejection_reasons.append(f"item_{idx}_text_too_long")
                continue

            valid_items.append({
                "id": str(item.get("id", f"mem_{idx}")),
                "category": category,
                "text": text,
                "status": str(item.get("status", "active")),
            })

        session.structured_persisted_context = valid_items
        session.context_acknowledged = True
        logger.info(
            f"📥 [CONTEXT ACKNOWLEDGED] Session {session.session_id}: "
            f"accepted={len(valid_items)} rejected={len(items) - len(valid_items)}"
        )
        await self._safe_send_json(
            session,
            {
                "type": "context_ack_v1",
                "context_request_id": request_id,
                "accepted_count": len(valid_items),
                "rejected_count": len(items) - len(valid_items),
                "rejection_reasons": rejection_reasons,
            },
        )

    async def _handle_session_finalize(self, session: CallSession, payload: dict[str, Any]) -> None:
        """Synthesize post-session artifacts in-memory without PostgreSQL writes and emit session_artifacts_v1."""
        request_id = str(payload.get("request_id") or uuid.uuid4())
        duration_sec = payload.get("duration_seconds")
        include_candidates = bool(payload.get("request_memory_candidates", True))
        logger.info(
            f"🏁 [SESSION FINALIZE] Session {session.session_id}: request_id={request_id}, duration={duration_sec}s"
        )

        await self.stt_coordinator.pause_session(session.session_id, reason="session_finalize")

        aggregated_emotions: list[dict[str, Any]] | None = None
        if settings.EMOTION_STREAMING_ENABLED:
            artifact = await self.emotion_coordinator.drain_and_build_artifact(
                session.session_id,
                user_turn_id=session.aggregator.user_turn_id,
            )
            if isinstance(artifact.get("scores"), dict) and artifact["scores"]:
                aggregated_emotions = scores_to_ui_breakdown(artifact["scores"])

        if not aggregated_emotions and session.turn_score_history:
            aggregated_emotions = aggregate_turn_scores(session.turn_score_history)

        synthesized = await self.synthesis_service.synthesize_session(
            session_id=session.session_id,
            turns=session.conversation_history,
            aggregated_emotions=aggregated_emotions,
            include_dass=True,
            include_memory_candidates=include_candidates,
        )

        await self._safe_send_json(
            session,
            {
                "type": "session_artifacts_v1",
                "request_id": request_id,
                "session_summary": synthesized.session_summary,
                "journal_delta": synthesized.journal_delta.model_dump(),
                "dass_assessment": (
                    synthesized.dass_assessment.model_dump()
                    if synthesized.dass_assessment is not None
                    else None
                ),
                "memory_candidates": [c.model_dump() for c in synthesized.memory_candidates],
            },
        )

    async def _handle_session_artifacts_ack(self, session: CallSession, payload: dict[str, Any]) -> None:
        """Confirm local encrypted commit and signal clean session closure."""
        request_id = str(payload.get("request_id") or uuid.uuid4())
        ack_status = payload.get("status", "committed_locally")
        logger.info(
            f"✅ [SESSION ARTIFACTS ACK] Session {session.session_id}: request_id={request_id}, status={ack_status}"
        )
        await self._safe_send_json(
            session,
            {
                "type": "session_finalized_v1",
                "request_id": request_id,
                "status": "closed",
            },
        )
        session.finalization_event.set()

    async def _safe_send_json(self, session: CallSession, data: dict[str, Any]) -> bool:
        try:
            await session.websocket.send_json(data)
            return True
        except Exception:
            return False

    async def _handle_start_call(self, session: CallSession, payload: dict[str, Any]) -> None:
        if "voice_mode" in payload and payload["voice_mode"]:
            session.voice_mode = str(payload["voice_mode"]).strip()

        interval_s = max(1, call_config.ai_call_interval_seconds)
        warning_s = max(0, min(call_config.ai_call_warning_seconds, interval_s - 1)) if interval_s > 1 else 0

        async with session._billing_lock:
            if session.billing_terminated:
                return
            if not session.billing_started:
                charge = await CallBillingService.charge_call_minute(
                    user_id=session.user_id,
                    session_id=session.session_id,
                    minute_index=1,
                    coins_cost=call_config.ai_call_coins_per_minute,
                )
                if not charge.success:
                    session.billing_terminated = True
                    await self._safe_send_json(
                        session,
                        {
                            "type": "call.billing_insufficient",
                            "session_id": session.session_id,
                            "required_coins": call_config.ai_call_coins_per_minute,
                            "coin_balance": charge.coin_balance,
                            "message": "Saldo koin tidak mencukupi untuk memulai telepon AI.",
                        },
                    )
                    try:
                        await session.websocket.close(code=4002)
                    except Exception:
                        pass
                    return

                session.billed_minutes = 1
                session.latest_coin_balance = charge.coin_balance
                session.billing_started = True
                session._billing_task = asyncio.create_task(self._run_billing_loop(session))

        logger.info(f"🚀 [CALL STARTED] Session {session.session_id} (Voice Mode: {session.voice_mode})")
        session.state = "listening"
        session.is_muted = False
        self.stt_coordinator.resume_session(session.session_id)
        await self._safe_send_json(
            session,
            {
                "type": "call_started",
                "session_id": session.session_id,
                "voice_mode": session.voice_mode,
                "billing": {
                    "coins_per_minute": call_config.ai_call_coins_per_minute,
                    "interval_seconds": interval_s,
                    "warning_seconds": warning_s,
                    "current_minute": session.billed_minutes,
                    "remaining_balance": session.latest_coin_balance,
                    "seconds_until_next_charge": interval_s,
                },
            },
        )

    async def _run_billing_loop(self, session: CallSession) -> None:
        try:
            while not session.billing_terminated and session.session_id in self._active_sessions:
                interval_s = max(1, call_config.ai_call_interval_seconds)
                warning_s = (
                    max(0, min(call_config.ai_call_warning_seconds, interval_s - 1))
                    if interval_s > 1
                    else 0
                )
                pre_warn_sleep = interval_s - warning_s

                if pre_warn_sleep > 0:
                    await asyncio.sleep(pre_warn_sleep)

                if session.billing_terminated or session.session_id not in self._active_sessions:
                    break

                if warning_s > 0:
                    current_bal = await CallBillingService.get_user_coin_balance(session.user_id)
                    effective_bal = current_bal if current_bal is not None else 0
                    will_expire = effective_bal < call_config.ai_call_coins_per_minute
                    await self._safe_send_json(
                        session,
                        {
                            "type": "call.billing_warning",
                            "session_id": session.session_id,
                            "seconds_remaining": warning_s,
                            "coin_balance": effective_bal,
                            "will_expire_if_zero": will_expire,
                        },
                    )
                    await asyncio.sleep(warning_s)

                if session.billing_terminated or session.session_id not in self._active_sessions:
                    break

                next_minute = session.billed_minutes + 1
                async with session._billing_lock:
                    if session.billing_terminated or session.session_id not in self._active_sessions:
                        break
                    charge = await CallBillingService.charge_call_minute(
                        user_id=session.user_id,
                        session_id=session.session_id,
                        minute_index=next_minute,
                        coins_cost=call_config.ai_call_coins_per_minute,
                    )

                if charge.success:
                    session.billed_minutes = next_minute
                    session.latest_coin_balance = charge.coin_balance
                    logger.info(
                        f"🪙 [BILLING MINUTE CHARGED] Session {session.session_id} | "
                        f"Minute {next_minute} | Balance={charge.coin_balance}"
                    )
                    await self._safe_send_json(
                        session,
                        {
                            "type": "call.billing_charged",
                            "session_id": session.session_id,
                            "current_minute": next_minute,
                            "coins_debited": charge.coins_debited,
                            "remaining_balance": charge.coin_balance,
                            "seconds_until_next_charge": interval_s,
                        },
                    )
                    continue

                logger.info(
                    f"🪙 [BILLING EXHAUSTED] Session {session.session_id} | "
                    f"Minute {next_minute} | Balance={charge.coin_balance} | Crisis={session.is_crisis_session}"
                )
                await self._terminate_session_due_to_billing(session, charge.coin_balance)
                break
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.error(f"❌ [BILLING LOOP ERROR] Session {session.session_id}: {exc}")

    async def _terminate_session_due_to_billing(self, session: CallSession, coin_balance: int) -> None:
        session.billing_terminated = True
        session.cancel_endpoint_timer()
        grace_s = max(0, call_config.ai_call_grace_seconds)

        await self._safe_send_json(
            session,
            {
                "type": "call.billing_exhausted",
                "session_id": session.session_id,
                "reason": "insufficient_coins",
                "coin_balance": coin_balance,
                "grace_seconds": grace_s,
                "is_crisis": session.is_crisis_session,
                "message": "Saldo koin Anda habis. Panggilan akan segera berakhir.",
            },
        )

        active_task = session._current_ai_task
        if active_task and not active_task.done():
            try:
                if session.is_crisis_session:
                    await asyncio.shield(active_task)
                elif grace_s > 0:
                    await asyncio.wait_for(asyncio.shield(active_task), timeout=grace_s)
            except (TimeoutError, asyncio.CancelledError, Exception):
                pass

        await self._safe_send_json(
            session,
            {
                "type": "call.ended_by_billing",
                "session_id": session.session_id,
                "reason": "insufficient_coins",
                "billed_minutes": session.billed_minutes,
                "is_crisis": session.is_crisis_session,
            },
        )
        # Allow client to complete session_finalize_v1 -> session_artifacts_ack_v1 before closing WS
        finalize_wait_s = min(8.0, max(1.5, float(grace_s)))
        try:
            await asyncio.wait_for(session.finalization_event.wait(), timeout=finalize_wait_s)
        except (TimeoutError, asyncio.CancelledError, Exception):
            pass
        try:
            await session.websocket.close(code=4002)
        except Exception:
            pass

    async def _handle_stt_partial(self, session: CallSession, payload: dict[str, Any]) -> None:
        text = payload.get("text", "").strip()
        user_turn_id = payload.get("user_turn_id", session.aggregator.user_turn_id)
        stt_session_id = payload.get("stt_session_id", 1)

        if session.aggregator.is_committed:
            return

        if user_turn_id != session.aggregator.user_turn_id:
            logger.info(
                f"🔄 [TURN AUTO-ALIGN PARTIAL] Session {session.session_id}: Aligning turn {session.aggregator.user_turn_id} -> {user_turn_id}"
            )
            session.aggregator.current_turn.user_turn_id = user_turn_id

        session.state = "user_speaking"
        session.cancel_endpoint_timer()
        session.aggregator.add_partial(text, stt_session_id)
        await self._evaluate_and_act(session)

    async def _handle_stt_final_segment(self, session: CallSession, payload: dict[str, Any]) -> None:
        text = payload.get("text", "").strip()
        user_turn_id = payload.get("user_turn_id", session.aggregator.user_turn_id)
        stt_session_id = payload.get("stt_session_id", 1)

        if session.aggregator.is_committed:
            logger.warning(f"⚠️ [STT FINAL DISCARDED] Turn already committed: {session.aggregator.user_turn_id}")
            return

        if user_turn_id != session.aggregator.user_turn_id:
            logger.info(
                f"🔄 [TURN AUTO-ALIGN FINAL] Session {session.session_id}: Aligning turn {session.aggregator.user_turn_id} -> {user_turn_id}"
            )
            session.aggregator.current_turn.user_turn_id = user_turn_id

        session.cancel_endpoint_timer()
        session.aggregator.add_final_segment(text, stt_session_id)
        logger.info(
            f"🎙️ [STT FINAL SEGMENT] Session {session.session_id} | Turn {user_turn_id} | "
            f"Session {stt_session_id}: {_safe_text_log(text)}"
        )
        await self._evaluate_and_act(session)

    async def _handle_stt_status(self, session: CallSession, payload: dict[str, Any]) -> None:
        status = payload.get("status", "")
        user_turn_id = payload.get("user_turn_id", session.aggregator.user_turn_id)
        stt_session_id = payload.get("stt_session_id", 1)

        if session.aggregator.is_committed:
            return

        if user_turn_id != session.aggregator.user_turn_id:
            session.aggregator.current_turn.user_turn_id = user_turn_id

        session.aggregator.update_stt_status(status, stt_session_id)
        logger.info(f"🎙️ [STT STATUS] Session {session.session_id} | Turn {user_turn_id}: status={status}")
        await self._evaluate_and_act(session)

    async def _handle_assistant_interrupt(self, session: CallSession, payload: dict[str, Any]) -> None:
        turn_id = payload.get("assistant_turn_id", session.assistant_turn_id)
        logger.info(f"⚡ [ASSISTANT INTERRUPT] Session {session.session_id} | Assistant Turn {turn_id}")

        session.cancel_active_ai_task()
        session.cancel_endpoint_timer()
        session.cancelled_assistant_turn_ids.add(turn_id)
        session.state = "interrupted"

        if settings.EMOTION_STREAMING_ENABLED:
            self.emotion_coordinator.flush_boundary(
                session.session_id,
                user_turn_id=session.aggregator.user_turn_id,
                reason="assistant_interrupt",
                advance_epoch=True,
            )

        # Prepare new user turn for immediate speaking
        session.aggregator.reset_for_new_turn()
        session.state = "listening"
        if not session.is_muted:
            self.stt_coordinator.resume_session(session.session_id)

        # Send structured interrupt ack and legacy ack
        await session.websocket.send_json({
            "type": "assistant.interrupted_ack",
            "call_id": session.session_id,
            "assistant_turn_id": turn_id,
        })
        await session.websocket.send_json({"type": "interrupted_ack"})

    async def _handle_playback_finished(self, session: CallSession, payload: dict[str, Any]) -> None:
        turn_id = payload.get("assistant_turn_id", session.assistant_turn_id)
        if turn_id in session.cancelled_assistant_turn_ids:
            logger.info(f"⚡ [PLAYBACK FINISHED IGNORED] Session {session.session_id}: Turn {turn_id} was cancelled")
            return

        logger.info(f"🔊 [PLAYBACK FINISHED CONFIRMED] Session {session.session_id}: Turn {turn_id}")
        session.state = "listening"

        if session.aggregator.is_committed:
            session.aggregator.reset_for_new_turn()

        if not session.is_muted:
            self.stt_coordinator.resume_session(session.session_id)

        await session.websocket.send_json({
            "type": "call.sync_state",
            "call_id": session.session_id,
            "state": "listening",
            "active_user_turn_id": session.aggregator.user_turn_id,
            "active_assistant_turn_id": session.assistant_turn_id,
        })

    async def _handle_force_commit(self, session: CallSession, payload: dict[str, Any]) -> None:
        user_turn_id = payload.get("user_turn_id", session.aggregator.user_turn_id)
        if session.aggregator.is_committed:
            return

        if user_turn_id != session.aggregator.user_turn_id:
            logger.info(
                f"🔄 [FORCE COMMIT AUTO-ALIGN] Session {session.session_id}: Aligning turn {session.aggregator.user_turn_id} -> {user_turn_id}"
            )
            session.aggregator.current_turn.user_turn_id = user_turn_id

        logger.info(f"👆 [USER FORCE COMMIT] Session {session.session_id} | Turn {user_turn_id}")
        await self.stt_coordinator.flush_and_commit(session.session_id, timeout_ms=350)
        await self.stt_coordinator.pause_session(session.session_id, reason="force_commit")
        transcript = session.aggregator.force_commit()
        if transcript.strip():
            await self._commit_turn_and_start_ai(session, transcript, reason="manual_commit")
        else:
            logger.info(
                f"ℹ️ [EMPTY FORCE COMMIT] Session {session.session_id}: Turn {user_turn_id} transcript is empty, resetting aggregator and keeping turn open"
            )
            session.aggregator.reset_for_new_turn(user_turn_id)
            session.state = "listening"
            if not session.is_muted:
                self.stt_coordinator.resume_session(session.session_id)
            await session.websocket.send_json({
                "type": "turn.keep_open",
                "call_id": session.session_id,
                "user_turn_id": user_turn_id,
                "restart_stt": True,
                "reason": "empty_force_commit",
            })

    async def _handle_call_sync(self, session: CallSession, payload: dict[str, Any]) -> None:
        await session.websocket.send_json({
            "type": "call.sync_state",
            "call_id": session.session_id,
            "state": session.state,
            "active_user_turn_id": session.aggregator.user_turn_id,
            "active_assistant_turn_id": session.assistant_turn_id,
        })

    # --------------------------------------------------------------------------
    # Evaluation & Scheduling
    # --------------------------------------------------------------------------

    async def _evaluate_and_act(self, session: CallSession) -> None:
        if session.aggregator.is_committed:
            return

        result = session.aggregator.evaluate_turn()
        user_turn_id = session.aggregator.user_turn_id

        if result.decision == "COMMIT":
            final_transcript = session.aggregator.commit(reason=result.reason)
            if final_transcript.strip():
                await self._commit_turn_and_start_ai(session, final_transcript, result.reason)
            else:
                session.aggregator.reset_for_new_turn(user_turn_id)
                await session.websocket.send_json({
                    "type": "turn.keep_open",
                    "call_id": session.session_id,
                    "user_turn_id": user_turn_id,
                    "restart_stt": True,
                    "reason": "empty_transcript",
                })

        elif result.decision == "KEEP_OPEN":
            await session.websocket.send_json({
                "type": "turn.keep_open",
                "call_id": session.session_id,
                "user_turn_id": user_turn_id,
                "restart_stt": True,
                "wait_ms": result.wait_ms,
                "reason": result.reason,
            })
            self._schedule_endpoint_timer(session, user_turn_id, result.wait_ms)

        elif result.decision == "WAIT":
            self._schedule_endpoint_timer(session, user_turn_id, result.wait_ms)

    def _schedule_endpoint_timer(self, session: CallSession, user_turn_id: int, wait_ms: int) -> None:
        session.cancel_endpoint_timer()

        async def _timer_worker() -> None:
            try:
                await asyncio.sleep(wait_ms / 1000.0)
                if session.aggregator.user_turn_id == user_turn_id and not session.aggregator.is_committed:
                    logger.info(f"⏳ [ENDPOINT TIMER FIRED] Session {session.session_id}: Turn {user_turn_id} after {wait_ms}ms")
                    eval_res = session.aggregator.evaluate_turn()
                    if eval_res.decision == "COMMIT":
                        transcript = session.aggregator.commit(reason=eval_res.reason)
                        if transcript.strip():
                            await self._commit_turn_and_start_ai(session, transcript, eval_res.reason)
                    elif eval_res.decision == "KEEP_OPEN":
                        await session.websocket.send_json({
                            "type": "turn.keep_open",
                            "call_id": session.session_id,
                            "user_turn_id": user_turn_id,
                            "restart_stt": True,
                            "wait_ms": eval_res.wait_ms,
                            "reason": eval_res.reason,
                        })
                        self._schedule_endpoint_timer(session, user_turn_id, eval_res.wait_ms)
                    elif eval_res.decision == "WAIT":
                        if eval_res.wait_ms <= 80:
                            transcript = session.aggregator.commit(reason=eval_res.reason)
                            if transcript.strip():
                                await self._commit_turn_and_start_ai(session, transcript, eval_res.reason)
                        else:
                            self._schedule_endpoint_timer(session, user_turn_id, eval_res.wait_ms)
            except asyncio.CancelledError:
                pass
            except Exception as ex:
                logger.error(f"⚠️ [ENDPOINT TIMER ERROR] Session {session.session_id}: {ex}")

        session._endpoint_timer_task = asyncio.create_task(_timer_worker())

    async def _commit_turn_and_start_ai(self, session: CallSession, final_transcript: str, reason: str) -> None:
        session.cancel_endpoint_timer()
        session.cancel_active_ai_task()

        user_turn_id = session.aggregator.user_turn_id
        session.assistant_turn_id += 1
        assistant_turn_id = session.assistant_turn_id
        session.state = "ai_thinking"

        # Immediately close upstream ElevenLabs STT connection for half-duplex cost control
        await self.stt_coordinator.pause_session(session.session_id, reason="ai_thinking")

        logger.info(
            f"🎯 [COMMIT & START AI] Session {session.session_id} | User Turn {user_turn_id} -> "
            f"Assistant Turn {assistant_turn_id} | Reason: '{reason}' | {_safe_text_log(final_transcript)}"
        )


        # Notify client turn committed
        await session.websocket.send_json({
            "type": "turn.committed",
            "call_id": session.session_id,
            "user_turn_id": user_turn_id,
            "final_transcript": final_transcript,
            "endpoint_reason": reason,
        })

        # Notify client AI is thinking with structured IDs
        await session.websocket.send_json({
            "type": "ai.thinking",
            "call_id": session.session_id,
            "assistant_turn_id": assistant_turn_id,
        })

        # Record thesis evaluation metrics
        if call_config.enable_thesis_logging:
            metrics = session.aggregator.get_turn_metrics()
            session.thesis_metrics_log.append(metrics)
            logger.info(f"📊 [THESIS METRICS] Session {session.session_id}: {metrics}")

        # Update conversation history
        if session.conversation_history and session.conversation_history[-1].role == "user":
            session.conversation_history[-1] = LLMMessage(role="user", content=final_transcript)
        else:
            session.conversation_history.append(LLMMessage(role="user", content=final_transcript))

        # 1. Emotion resolution: non-blocking temporal snapshot (when streaming enabled) or legacy path
        analysis_result: dict[str, Any] | None = None
        precomputed_emotion: EmotionDetectionResult | None = None
        temporal_snapshot: TemporalEmotionSnapshot | None = None

        if settings.EMOTION_STREAMING_ENABLED:
            # Flush remaining audio tail non-blockingly and immediately snapshot completed segments
            self.emotion_coordinator.flush_boundary(
                session.session_id,
                user_turn_id=user_turn_id,
                reason="turn_commit",
                advance_epoch=True,
            )
            temporal_snapshot = self.emotion_coordinator.get_snapshot(
                session.session_id,
                current_turn_id=user_turn_id,
            )
            session.latest_emotion_snapshot = temporal_snapshot
            if temporal_snapshot.scores:
                session.turn_score_history.append(dict(temporal_snapshot.scores))
            precomputed_emotion = self.emotion_coordinator.snapshot_to_detection_result(temporal_snapshot)

            # Notify mobile client with truthful temporal emotion state (no fabricated scores)
            await session.websocket.send_json({
                "type": "emotion_result",
                "status": temporal_snapshot.status.value,
                "source": temporal_snapshot.source.value,
                "coverage": temporal_snapshot.coverage,
                "speech_analyzed_ms": temporal_snapshot.speech_analyzed_ms,
                "segment_count": temporal_snapshot.segment_count,
                "primary_emotion": temporal_snapshot.primary_emotion,
                "secondary_emotion": temporal_snapshot.secondary_emotion,
                "confidence": temporal_snapshot.confidence,
                "scores": temporal_snapshot.scores,
                "emotions_breakdown": [
                    {
                        "class_id": cid,
                        "name": meta["name"],
                        "label": meta["label"],
                        "emoji": meta["emoji"],
                        "percent": round(float((temporal_snapshot.scores or {}).get(meta["name"], 0.0)), 4),
                        "color": meta["color"],
                    }
                    for cid, meta in MLEmotionDetectorService.EMOTION_2VEC_CLASSES.items()
                ]
                if temporal_snapshot.scores
                else [],
            })
        else:
            try:
                buf = audio_buffer_service.get_or_create_buffer(session.session_id)
                turn_audio_bytes = buf.get_full_audio() if buf.total_bytes > 0 else None
                buf.clear()
                analysis_result = await MLEmotionDetectorService.predict_message_emotion(
                    final_transcript, audio_bytes=turn_audio_bytes
                )
                scores = {item["name"]: float(item["percent"]) for item in analysis_result.get("emotions_breakdown", [])}
                if scores:
                    session.turn_score_history.append(scores)
                precomputed_emotion = EmotionDetectionResult(
                    primary_emotion=analysis_result.get("primary_emotion", "neutral"),
                    confidence=float(analysis_result.get("confidence", 0.5)),
                    intensity=float(analysis_result.get("intensity", 0.5)),
                    secondary_emotion=analysis_result.get("secondary_emotion"),
                    scores=scores,
                    model_used=analysis_result.get("model_name", "text-lexicon-heuristic"),
                    latency_ms=float(analysis_result.get("latency_ms", 0.0)),
                )
                await self._safe_send_json(
                    session,
                    {
                        "type": "emotion_result",
                        "status": "ready",
                        "source": analysis_result.get("source", "text_heuristic"),
                        "primary_emotion": precomputed_emotion.primary_emotion,
                        "secondary_emotion": precomputed_emotion.secondary_emotion,
                        "confidence": precomputed_emotion.confidence,
                        "scores": scores,
                        "emotions_breakdown": scores_to_ui_breakdown(scores),
                    },
                )
            except Exception as emo_err:
                logger.warning(f"⚠️ [EMOTION DETECTION EXCEPTION] Session {session.session_id}: {emo_err}")

        session.current_task_id = assistant_turn_id
        session._current_ai_task = asyncio.create_task(
            self._process_ai_response_pipeline(
                session,
                assistant_turn_id,
                precomputed_emotion=precomputed_emotion,
                temporal_emotion=temporal_snapshot,
            )
        )

        # Save user message and emotion to DB ONLY in non-private modes
        if not CallPersistenceService.is_private_session(session):
            asyncio.create_task(
                self._save_message_to_db(session, "user", final_transcript, analysis_result=analysis_result)
            )


    # Legacy method wrapper
    async def handle_user_transcript(self, session: CallSession, user_text: str) -> None:
        if not user_text.strip():
            return
        session.aggregator.add_final_segment(user_text, stt_session_id=1)
        transcript = session.aggregator.commit(reason="legacy_user_transcript")
        await self._commit_turn_and_start_ai(session, transcript, reason="legacy_user_transcript")

    async def _send_session_summary_event(self, session: CallSession) -> None:
        """Send quick per-speech turn transcript payload over WebSocket without calling external LLM."""
        try:
            transcript_list = [
                {"role": m.role, "content": m.content}
                for m in session.conversation_history
                if m.role in ("user", "assistant") and m.content and m.content.strip()
            ]

            turn = session.latest_orchestration_turn
            snap = session.latest_emotion_snapshot

            if settings.EMOTION_STREAMING_ENABLED or snap is not None:
                active_snap = snap or self.emotion_coordinator.get_snapshot(session.session_id)
                stress_level = (
                    "Tinggi"
                    if (turn and turn.safety_decision.risk_level in ["high", "critical"])
                    else ("Sedang" if (turn and turn.safety_decision.risk_level == "medium") else "Rendah")
                )
                has_valid_scores = (
                    active_snap.status in (EmotionWindowStatus.READY, EmotionWindowStatus.PARTIAL)
                    and bool(active_snap.scores)
                    and active_snap.primary_emotion is not None
                )
                emotion_analysis: dict[str, Any] = {
                    "status": active_snap.status.value,
                    "source": active_snap.source.value,
                    "coverage": active_snap.coverage,
                    "speech_analyzed_ms": active_snap.speech_analyzed_ms,
                    "speech_received_ms": active_snap.speech_received_ms,
                    "wall_span_ms": active_snap.wall_span_ms,
                    "segment_count": active_snap.segment_count,
                    "dominant_emotion": active_snap.primary_emotion.capitalize() if has_valid_scores and active_snap.primary_emotion else None,
                    "calm_score": (
                        f"{int(round((active_snap.scores or {}).get('neutral', 0.0) * 100))}%"
                        if has_valid_scores
                        else None
                    ),
                    "stress_level": stress_level,
                    "empathy_level": "Sangat Tinggi",
                    "ai_insight": "Pengguna sedang berdialog dengan EVA AI.",
                    "scores": active_snap.scores if has_valid_scores else None,
                    "emotions_breakdown": [],
                }
            elif turn and turn.emotion and turn.emotion.scores:
                dominant = turn.emotion.primary_emotion.capitalize()
                scores = turn.emotion.scores
                stress_level = "Tinggi" if turn.safety_decision.risk_level in ["high", "critical"] else ("Sedang" if turn.safety_decision.risk_level == "medium" else "Rendah")
                calm_pct = round(scores.get("neutral", 0.0), 2)
                happy_pct = round(scores.get("happy", 0.0), 2)
                distress_pct = round(
                    min(1.0, scores.get("sad", 0.0) + scores.get("fearful", 0.0) + scores.get("angry", 0.0)),
                    2,
                )
                emotion_analysis = {
                    "status": getattr(turn.emotion, "status", EmotionWindowStatus.READY).value
                    if hasattr(getattr(turn.emotion, "status", None), "value")
                    else "ready",
                    "source": getattr(turn.emotion, "source", "text_heuristic").value
                    if hasattr(getattr(turn.emotion, "source", None), "value")
                    else "text_heuristic",
                    "dominant_emotion": dominant,
                    "calm_score": f"{int(calm_pct * 100)}%",
                    "stress_level": stress_level,
                    "empathy_level": "Sangat Tinggi",
                    "ai_insight": "Pengguna sedang berdialog dengan EVA AI.",
                    "emotions_breakdown": [
                        {"label": "Ketenangan & Kedamaian", "emoji": "😌", "percent": calm_pct, "color": "#4ECDC4"},
                        {"label": "Bahagia & Puas", "emoji": "😃", "percent": happy_pct, "color": "#FFE6A7"},
                        {"label": "Tingkat Stres / Cemas", "emoji": "😟", "percent": distress_pct, "color": "#FF8B94"},
                    ],
                }
            else:
                emotion_analysis = {
                    "status": "unavailable",
                    "source": "unavailable",
                    "coverage": 0.0,
                    "dominant_emotion": None,
                    "calm_score": None,
                    "stress_level": None,
                    "empathy_level": "Sangat Tinggi",
                    "ai_insight": "Pengguna sedang berdialog dengan EVA AI.",
                    "emotions_breakdown": [],
                }

            summary_payload = {
                "type": "voice_session_summary",
                "session_id": session.session_id,
                "emotion_analysis": emotion_analysis,
                "transcript": transcript_list,
            }

            await session.websocket.send_json(summary_payload)
            logger.info(f"📊 [SENT TURN SPEECH SUMMARY] Session {session.session_id}: Sent {len(transcript_list)} transcript messages via WebSocket.")
        except Exception as e:
            logger.error(f"⚠️ [SUMMARY EVENT EXCEPTION] Session {session.session_id}: {e}")

    async def _process_ai_response_pipeline(
        self,
        session: CallSession,
        task_id: int,
        precomputed_emotion: EmotionDetectionResult | None = None,
        temporal_emotion: TemporalEmotionSnapshot | None = None,
    ) -> None:
        t_start = time.perf_counter()
        t_llm_first_token: float | None = None
        t_tts_first_audio: float | None = None

        try:
            tts_provider = TTSFactory.get_provider()

            logger.info(
                f"🤖 [AI ORCHESTRATION PIPELINE START] Session {session.session_id} (Assistant Turn {task_id}): "
                f"Using Multi-Stage AIOrchestrator & TTS '{tts_provider.__class__.__name__}'"
            )

            session.state = "ai_speaking"

            # Ambil pesan teks user terakhir untuk dievaluasi oleh multi-agent orchestrator
            user_content = ""
            for msg in reversed(session.conversation_history):
                if msg.role == "user" and msg.content:
                    user_content = msg.content
                    break

            # Eksekusi Orkestrasi: Emotion + Symptoms + Risk + SafetyGate + Qdrant RAG + DASS Profiling + Personalization
            turn = await self.orchestrator.prepare_turn(
                user_text=user_content or "Halo Eva",
                conversation_history=session.conversation_history,
                dass_scores=session.dass_scores,
                user_name=session.user_name,
                precomputed_emotion=precomputed_emotion,
                structured_persisted_context=(
                    session.structured_persisted_context
                    if session.privacy_mode != "incognito"
                    else None
                ),
                temporal_emotion=temporal_emotion,
                allow_sync_audio_fallback=(not settings.EMOTION_STREAMING_ENABLED),
                is_crisis_session=session.is_crisis_session,
            )
            session.latest_orchestration_turn = turn

            # Notifikasi darurat ke WebSocket jika Safety Gate mendeteksi skenario krisis
            if turn.is_crisis:
                session.is_crisis_session = True
                logger.warning(f"🚨 [CALL CRISIS ALERT] Session {session.session_id}: Safety Gate escalated to crisis protocol!")
                try:
                    await CallPersistenceService.record_safety_event(
                        session,
                        risk_level=getattr(turn.safety_decision, "risk_level", "high") or "high",
                        risk_type=getattr(turn.safety_decision, "risk_type", None),
                        reasoning=getattr(turn.safety_decision, "reasoning", None),
                    )
                except Exception as db_err:
                    logger.warning(f"Failed to persist crisis safety event: {db_err}")
                try:
                    await session.websocket.send_json({
                        "type": "ai.crisis_escalation",
                        "call_id": session.session_id,
                        "assistant_turn_id": task_id,
                        "risk_level": turn.safety_decision.risk_level,
                        "protocol_action": str(turn.safety_decision.response_policy),
                        "hotline": "Hotline Dinkes (WhatsApp 0813-8007-3120) / Kemenkes 119 ext 8",
                        "hotline_url": "https://api.whatsapp.com/send/?phone=6281380073120&text=halo%20kak%2C%20saya%20ingin%20bercerita%20mengenai...&type=phone_number&app_absent=0",
                    })
                except Exception as ws_err:
                    logger.warning(f"Failed to send crisis event over websocket: {ws_err}")

            # Dynamic Voice Resolution: Voice Character Mode + Guarded Adaptive Emotion Modulation
            detected_emo = turn.emotion.primary_emotion if turn.emotion else "neutral"
            confidence = turn.emotion.confidence if turn.emotion else 0.5
            intensity = getattr(turn.emotion, "intensity", 0.5) if turn.emotion else 0.5
            raw_risk = turn.safety_decision.risk_level if turn.safety_decision else "low"
            risk = (
                raw_risk
                if raw_risk in ("high", "critical")
                else ("high" if session.is_crisis_session else raw_risk)
            )
            snap_ref = temporal_emotion or getattr(turn.emotion, "temporal_snapshot", None)

            dyn_res = resolve_dynamic_voice_style(
                mode_id=session.voice_mode,
                detected_emotion=detected_emo,
                confidence=confidence,
                intensity=intensity,
                risk_level=risk,
                emotion_status=snap_ref.status.value if snap_ref else None,
                emotion_source=snap_ref.source.value if snap_ref else None,
                segment_count=snap_ref.segment_count if snap_ref else None,
            )
            delivery_style = dyn_res.delivery_style
            audio_tag = dyn_res.audio_tag
            effective_voice_id = dyn_res.voice_id

            logger.info(
                f"🎭 [DYNAMIC VOICE MAPPING] Session {session.session_id} | "
                f"Mode: '{dyn_res.mode.id}' ({dyn_res.mode.name}) | "
                f"User: '{detected_emo}' ({int(confidence*100)}%) -> "
                f"Voice: '{effective_voice_id}' | Style: '{delivery_style}' | Settings: {dyn_res.voice_settings} "
                f"(Override: {dyn_res.is_emotion_override})"
            )

            # LatencyAwareSentenceChunker buffers pure conversational text without text-tag pollution.
            # Emotion is controlled via the official ElevenLabs voice_settings contract.
            chunker = LatencyAwareSentenceChunker(delivery_style=delivery_style, audio_tag="")
            full_display_parts: list[str] = []
            total_audio_bytes = 0
            is_ttd = isinstance(tts_provider, ElevenLabsTTDProvider)

            # Instrument LLM token stream to record TTFT
            async def _instrumented_token_stream():
                nonlocal t_llm_first_token
                async for tok in turn.token_stream:
                    if session.current_task_id != task_id or task_id in session.cancelled_assistant_turn_ids:
                        break
                    if t_llm_first_token is None:
                        t_llm_first_token = time.perf_counter()
                        ttft_ms = (t_llm_first_token - t_start) * 1000.0
                        logger.info(f"⚡ [LLM TTFT] Session {session.session_id} (Turn {task_id}): First token in {ttft_ms:.1f}ms")
                    yield tok

            if is_ttd:
                # Concurrent true streaming via ElevenLabs TTD WebSocket with dynamically resolved voice and voice_settings
                ttd_session = tts_provider.create_session(
                    voice_id=effective_voice_id,
                    voice_settings=dyn_res.voice_settings,
                )
                session._active_ttd_session = ttd_session
                try:
                    await ttd_session.connect()

                    async for ref_chunk, sentence_audio in ttd_session.stream_sentence_audio(
                        chunker.chunk_stream(_instrumented_token_stream())
                    ):
                        if session.current_task_id != task_id or task_id in session.cancelled_assistant_turn_ids:
                            logger.info(f"⚡ [TTD STREAM INTERRUPTED] Session {session.session_id}")
                            break

                        if t_tts_first_audio is None:
                            t_tts_first_audio = time.perf_counter()
                            ttfa_ms = (t_tts_first_audio - t_start) * 1000.0
                            logger.info(f"⚡ [TTD TTFA] Session {session.session_id} (Turn {task_id}): First audio chunk in {ttfa_ms:.1f}ms")

                        text_to_show = ref_chunk.display_text if ref_chunk else ""
                        seq = ref_chunk.sequence if ref_chunk else (len(full_display_parts) + 1)
                        if text_to_show:
                            full_display_parts.append(text_to_show)

                        # Emit clean transcript chunk to Flutter
                        await session.websocket.send_json({
                            "type": "ai.transcript_chunk",
                            "call_id": session.session_id,
                            "assistant_turn_id": task_id,
                            "sequence": seq,
                            "text": text_to_show,
                        })

                        # Emit audio chunk
                        total_audio_bytes += len(sentence_audio)
                        b64_audio = base64.b64encode(sentence_audio).decode("ascii")
                        await session.websocket.send_json({
                            "type": "ai.audio_chunk",
                            "call_id": session.session_id,
                            "assistant_turn_id": task_id,
                            "sequence": seq,
                            "text": text_to_show,
                            "audio_base64": b64_audio,
                            "envelope": [],
                        })
                        logger.info(
                            f"🔊 [OUTGOING TTD AUDIO CHUNK {seq}] Session {session.session_id}: "
                            f"Sent {len(sentence_audio)} bytes ({_safe_text_log(text_to_show)})"
                        )

                except Exception as ttd_err:
                    logger.error(f"⚠️ [TTD STREAMING ERROR] Session {session.session_id}: {ttd_err}")
                    # If failure happened before any audio reached Flutter, gracefully fallback to REST
                    if total_audio_bytes == 0:
                        logger.warning(f"🔄 [FALLBACK TO REST TTS] Session {session.session_id}: Attempting fallback synthesis...")
                        remaining_text = "".join(full_display_parts).strip() or "Aku di sini mendengarkanmu. Ceritakan apa yang sedang kamu rasakan."
                        audio_fb = None
                        try:
                            logger.info(f"🔄 [FALLBACK TO ELEVENLABS REST] Session {session.session_id}: Synthesizing with voice {effective_voice_id}")
                            fallback_provider = TTSFactory.get_provider("elevenlabs_rest", force_new=True)
                            audio_fb = await fallback_provider.synthesize(
                                remaining_text,
                                voice_id=effective_voice_id,
                                voice_settings=dyn_res.voice_settings,
                            )
                        except Exception as fb_err:
                            logger.error(f"⚠️ [ELEVENLABS REST FALLBACK ERROR] {fb_err}. Falling back to EdgeTTS...")
                            fallback_provider = TTSFactory.get_provider("edge_tts", force_new=True)
                            audio_fb = await fallback_provider.synthesize(remaining_text)
                        if audio_fb:
                            total_audio_bytes += len(audio_fb)
                            b64_fb = base64.b64encode(audio_fb).decode("ascii")
                            await session.websocket.send_json({
                                "type": "ai.transcript_chunk",
                                "call_id": session.session_id,
                                "assistant_turn_id": task_id,
                                "sequence": 1,
                                "text": remaining_text,
                            })
                            await session.websocket.send_json({
                                "type": "ai.audio_chunk",
                                "call_id": session.session_id,
                                "assistant_turn_id": task_id,
                                "sequence": 1,
                                "text": remaining_text,
                                "audio_base64": b64_fb,
                                "envelope": [],
                            })
                finally:
                    await ttd_session.close()
                    session._active_ttd_session = None

            else:
                # Fallback path for EdgeTTS, MockTTS, or OpenAI
                seq = 0
                async for chunk in chunker.chunk_stream(_instrumented_token_stream()):
                    if session.current_task_id != task_id or task_id in session.cancelled_assistant_turn_ids:
                        break

                    seq += 1
                    full_display_parts.append(chunk.display_text)

                    # Send transcript chunk
                    await session.websocket.send_json({
                        "type": "ai.transcript_chunk",
                        "call_id": session.session_id,
                        "assistant_turn_id": task_id,
                        "sequence": seq,
                        "text": chunk.display_text,
                    })

                    # Synthesize
                    chunk_audio = None
                    envelope = []
                    try:
                        tts_target_text = chunk.tts_text if chunk.is_first else chunk.display_text
                        if hasattr(tts_provider, "synthesize_with_envelope"):
                            chunk_audio, envelope = await tts_provider.synthesize_with_envelope(
                                tts_target_text, voice_id=effective_voice_id
                            )
                        else:
                            chunk_audio = await tts_provider.synthesize(
                                tts_target_text, voice_id=effective_voice_id
                            )

                        if chunk_audio:
                            total_audio_bytes += len(chunk_audio)
                            b64_audio = base64.b64encode(chunk_audio).decode("ascii")
                            await session.websocket.send_json({
                                "type": "ai.audio_chunk",
                                "call_id": session.session_id,
                                "assistant_turn_id": task_id,
                                "sequence": seq,
                                "text": chunk.display_text,
                                "audio_base64": b64_audio,
                                "envelope": envelope,
                            })
                    except Exception as synth_ex:
                        logger.error(f"⚠️ [SYNTHESIS EXCEPTION SENTENCE {seq}] {synth_ex}")

            # Check if interrupted during generation
            if session.current_task_id != task_id or task_id in session.cancelled_assistant_turn_ids:
                logger.info(f"⚡ [ASSISTANT TURN CANCELLED DISCARD] Session {session.session_id} (Turn {task_id})")
                return

            full_spoken_text = " ".join(full_display_parts).strip()
            if not full_spoken_text:
                full_spoken_text = "Aku di sini mendengarkanmu. Ceritakan apa yang sedang kamu rasakan."

            # Save clean assistant response to conversation history and DB (no-op DB in private modes)
            clean_history_text = strip_audio_tags(full_spoken_text)
            session.conversation_history.append(
                LLMMessage(role="assistant", content=clean_history_text)
            )
            if not CallPersistenceService.is_private_session(session):
                await self._save_message_to_db(session, "assistant", clean_history_text)

            t_end = time.perf_counter()
            total_duration_ms = (t_end - t_start) * 1000.0
            logger.info(
                f"✅ [AI SPEECH COMPLETE] Session {session.session_id} (Assistant Turn {task_id}): "
                f"Total {len(full_display_parts)} sentences, {total_audio_bytes} audio bytes in {total_duration_ms:.1f}ms."
            )

            # Signal speech completion
            await session.websocket.send_json({
                "type": "ai.speech_finished",
                "call_id": session.session_id,
                "assistant_turn_id": task_id,
            })
            await self._send_session_summary_event(session)

        except asyncio.CancelledError:
            logger.info(f"⚡ [AI PIPELINE CANCELLED] Session {session.session_id} (Assistant Turn {task_id})")
            if session.current_task_id == task_id:
                session.state = "interrupted"
        except Exception as e:
            logger.error(f"❌ [AI PIPELINE ERROR] Session {session.session_id} (Assistant Turn {task_id}): {e}")
            if session.current_task_id == task_id:
                if session.aggregator.is_committed:
                    session.aggregator.reset_for_new_turn()
                session.state = "listening"
                if not session.is_muted:
                    self.stt_coordinator.resume_session(session.session_id)
                await self._safe_send_json(session, {"type": "error", "message": str(e)})
                await self._safe_send_json(
                    session,
                    {
                        "type": "call.sync_state",
                        "call_id": session.session_id,
                        "state": "listening",
                        "active_user_turn_id": session.aggregator.user_turn_id,
                        "active_assistant_turn_id": session.assistant_turn_id,
                    },
                )


call_session_manager = CallSessionManager()
