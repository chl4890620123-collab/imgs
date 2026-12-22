from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from project import DialogueLine, VoiceProfile


class PiperTTS:
    """Optional offline TTS backend using a user-installed Piper binary/model.

    No network calls are made. The user must supply a model whose license allows
    their intended use; this module does not download or bundle voice weights.
    """

    def __init__(self, executable: str | None = None, model: str | Path | None = None):
        configured = executable or os.getenv("PIPER_BIN", "piper")
        self.executable = shutil.which(configured) or (
            str(Path(configured).expanduser().resolve())
            if Path(configured).expanduser().is_file() else None
        )
        configured_model = model or os.getenv("PIPER_MODEL")
        self.model = Path(configured_model).expanduser().resolve() if configured_model else None
        if not self.executable:
            raise RuntimeError(
                "Piper 실행 파일을 찾을 수 없습니다. Piper를 설치하거나 PIPER_BIN을 설정하세요."
            )
        if self.model is None or not self.model.is_file():
            raise RuntimeError(
                "PIPER_MODEL에 내려받은 음성 모델(.onnx) 경로를 설정하세요. "
                "모델 파일과 라이선스는 직접 확인해야 합니다."
            )

    def generate(self, line: DialogueLine, profile: VoiceProfile, out_file: str | Path) -> Path:
        out = Path(out_file)
        out.parent.mkdir(parents=True, exist_ok=True)
        # VoiceProfile.speed uses a 0..100 direction scale; Piper uses length_scale.
        length_scale = max(0.65, min(1.5, 1.25 - float(profile.speed) / 200.0))
        command = [
            self.executable,
            "--model", str(self.model),
            "--output_file", str(out),
            "--length_scale", f"{length_scale:.3f}",
        ]
        subprocess.run(
            command,
            input=line.text.strip(),
            text=True,
            capture_output=True,
            check=True,
            timeout=300,
        )
        if not out.is_file() or out.stat().st_size < 44:
            raise RuntimeError("Piper가 유효한 WAV 파일을 만들지 못했습니다.")
        return out
