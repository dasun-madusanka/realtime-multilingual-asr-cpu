import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.config import settings
from app.session import CallSession

router = APIRouter()
log = logging.getLogger(__name__)

SUPPORTED_LANGUAGES = {"auto", "en", "zh", "id"}


async def send_error(ws: WebSocket, message: str) -> None:
    await ws.send_json({"type": "error", "message": message})


@router.websocket("/ws/transcribe")
async def transcribe(ws: WebSocket) -> None:
    await ws.accept()
    session: CallSession | None = None

    try:
        while True:
            msg = await ws.receive()

            if msg["type"] == "websocket.disconnect":
                raise WebSocketDisconnect()

            if msg.get("text") is not None:
                data = json.loads(msg["text"])

                if data.get("type") == "start":
                    language = data.get("language", "auto")
                    if language not in SUPPORTED_LANGUAGES:
                        await send_error(ws, f"Unsupported language: {language}")
                        continue
                    if data.get("sample_rate") != settings.sample_rate:
                        await send_error(ws, "Audio must be 16 kHz mono PCM")
                        continue

                    session = CallSession(language=language, engine=ws.app.state.engine)
                    log.info("call %s started (%s)", session.call_id, language)
                    await ws.send_json({"type": "started", "call_id": session.call_id})

                elif data.get("type") == "stop":
                    if session is None:
                        await send_error(ws, "No active call")
                        continue
                    await ws.send_json(await session.finish())
                    log.info("call %s finished", session.call_id)
                    session = None

            elif msg.get("bytes") is not None:
                if session is None:
                    await send_error(ws, "Send a start message before audio")
                    continue
                result = await session.add_chunk(msg["bytes"])
                if result:
                    await ws.send_json(result)

    except WebSocketDisconnect:
        if session:
            log.warning("call %s disconnected before stop", session.call_id)
    except json.JSONDecodeError:
        await send_error(ws, "Invalid JSON message")
        await ws.close()
    except Exception:
        log.exception("stream failed")
        await send_error(ws, "Internal server error")
        await ws.close()
