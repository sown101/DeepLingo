# app/features/shadowing/router.py
import os, tempfile
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Depends
from app.features.shadowing.service import ShadowingService
from app.features.shadowing.schemas import ShadowingScoreResponse
from app.features.shadowing.exceptions import (
    ShadowingServiceError, NoSpeechDetectedError
)

router = APIRouter()

def get_service():
    return ShadowingService()

@router.post("/score", response_model=ShadowingScoreResponse)
async def score_pronunciation(
    audio: UploadFile = File(...),
    reference_text: str = Form(...),
    language: str = Form("zh"),
    service: ShadowingService = Depends(get_service),
):
    """
    Chấm điểm phát âm so với câu gốc.

    **Form fields:**
    - `audio`: file âm thanh (wav/m4a/webm, mono 16kHz)
    - `reference_text`: câu gốc cần đọc
    - `language`: zh | zh-TW | ja | ko | en | vi
    """
    if not os.getenv("AZURE_SPEECH_KEY"):
        raise HTTPException(500, "AZURE_SPEECH_KEY chưa được cấu hình")

    ext = os.path.splitext(audio.filename or "a.wav")[1].lower()
    if ext not in (".wav", ".mp3", ".m4a", ".ogg", ".webm"):
        ext = ".wav"

    with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
        f.write(await audio.read())
        tmp_path = f.name

    try:
        return await service.assess(tmp_path, reference_text, language)
    except NoSpeechDetectedError as e:
        raise HTTPException(422, str(e))
    except ShadowingServiceError as e:
        raise HTTPException(500, str(e))
    finally:
        try: os.unlink(tmp_path)
        except: pass

#cat > /home/claude/shadowing_init.py << 'EOF'
# app/features/shadowing/__init__.py