import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.config import settings
from app.segmenter import SegmenterConfig
from app.session import CallSession

router = APIRouter()
log = logging.getLogger(__name__)

SUPPORTED_LANGUAGES = {"auto", "en", "zh", "id"}
MAX_CHUNK_BYTES = 32000  # 1 s of audio; real clients send 100 ms


@router.websocket("/ws/transcribe")
async def transcribe(ws: WebSocket) -> None:
    await ws.accept()
    send_lock = asyncio.Lock()
    session: CallSession | None = None

    # The receive loop and the decode worker both send, so take turns.
    async def send(message: dict) -> None:
        async with send_lock:
            await ws.send_json(message)

    async def send_error(message: str) -> None:
        await send({"type": "error", "message": message})

    ws.app.state.active_calls += 1
    try:
        while True:
            msg = await ws.receive()

            if msg["type"] == "websocket.disconnect":
                raise WebSocketDisconnect()

            if msg.get("bytes") is not None:
                chunk = msg["bytes"]
                if session is None:
                    await send_error("Send a start message before audio")
                elif len(chunk) > MAX_CHUNK_BYTES or len(chunk) % 2:
                    await send_error("Audio chunks must be 16-bit PCM, at most 1 s each")
                else:
                    session.add_chunk(chunk)
                continue

            data = json.loads(msg.get("text") or "{}")
            kind = data.get("type")

            if kind == "start":
                if session is not None:
                    await send_error("Call already started")
                    continue
                language = data.get("language", "auto")
                if language not in SUPPORTED_LANGUAGES:
                    await send_error(f"Unsupported language: {language}")
                    continue
                if data.get("sample_rate") != settings.sample_rate:
                    await send_error("Audio must be 16 kHz mono PCM")
                    continue

                session = CallSession(
                    language=language,
                    engine=ws.app.state.engine,
                    send=send,
                    partial_interval_ms=settings.partial_interval_ms,
                    segmenter_config=SegmenterConfig(
                        silence_rms=settings.silence_rms,
                        min_silence_ms=settings.min_silence_ms,
                        max_segment_ms=settings.max_segment_ms,
                    ),
                )
                log.info("call %s started (%s)", session.call_id, language)
                await send({"type": "started", "call_id": session.call_id})

            elif kind == "stop":
                if session is None:
                    await send_error("No active call")
                    continue
                result = await session.finish()
                await send(result)
                log.info(
                    "call %s done: %.1fs audio, first text %s ms, final %s ms",
                    session.call_id, result["audio_seconds"], result["first_text_ms"], result["final_ms"],
                )
                session = None

            else:
                await send_error(f"Unknown message type: {kind}")

    except WebSocketDisconnect:
        if session:
            log.warning("call %s disconnected before stop", session.call_id)
    except json.JSONDecodeError:
        await send_error("Invalid JSON message")
        await ws.close()
    except Exception:
        log.exception("stream failed")
        await send_error("Internal server error")
        await ws.close()
    finally:
        ws.app.state.active_calls -= 1
        if session:
            session.cancel()
