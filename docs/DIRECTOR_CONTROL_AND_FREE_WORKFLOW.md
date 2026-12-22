# 촬영 감독 패널 및 무료 제작 워크플로

이 문서는 Saseok Studio의 카메라 구도, 촬영 방향, 조명, 색채, 명암 설정과 유료 서비스 의존성을 설명합니다.

## 1. 추가된 촬영 감독 패널

Studio의 **3D 모델링 — 실제 Blender 편집** 영역에 **촬영 감독** 패널이 추가되었습니다. 설정은 선택한 컷의 `media/3d/<SHOT_ID>/scene.json`에 저장되고, Blender 씬 생성 시 실제 렌더 설정으로 적용됩니다.

| 설정 | 선택/범위 | 적용 |
|---|---|---|
| 샷 크기 | 와이드 / 미디엄 / 클로즈업 / 인물 클로즈업 | 카메라-피사체 거리 |
| 카메라 앵글 | 아이레벨 / 로우 / 하이 / 더치 | 카메라 높이와 롤 |
| 카메라 움직임 | 고정 / 돌리 인 / 돌리 아웃 / 팬 좌우 / 틸트 상하 | 카메라 위치 또는 회전 키프레임 |
| 렌즈 | 10–200mm | 카메라 초점거리 |
| 색감 프리셋 | Neutral / Film Noir / Teal & Orange / Warm Cinema / Cold Thriller | 색보정 기본값 |
| 노출 | -5 ~ +5 EV | Blender View Settings |
| 감마 | 0.1 ~ 3.0 | Blender View Settings |
| 명암 대비 | 0 ~ 2 | Compositor |
| 채도 | 0 ~ 2 | Compositor |
| 색온도 | 2000–12000K | 장면 조명 색상 |
| 주광/보조광/역광 | 각 0–100000 | Key / Fill / Rim 광원 에너지 |
| 그림자 부드러움 | 0.1–100 | Key Area Light 크기 |
| 피사계 심도 | 켜기/끄기 | 카메라 초점 거리와 F-stop |

### 사용 순서

1. Studio를 실행하고 영상 생성 메뉴에서 장면과 컷을 선택합니다.
2. **3D 모델링 — 실제 Blender 편집**을 펼칩니다.
3. 촬영 감독 패널에서 샷 크기, 앵글, 카메라 움직임, 렌즈, 색감과 명암을 설정합니다.
4. **촬영 설정 저장 (씬 생성 전)**을 누릅니다.
5. **선택 컷 3D 씬 만들기**를 실행합니다.
6. **첫 프레임 미리보기**로 구도와 색감을 확인합니다.
7. 필요하면 **Blender에서 편집**을 눌러 세부 조명, 카메라, 재질, 심도와 키프레임을 직접 조정합니다.
8. Ctrl+S로 저장하고 Studio에서 다시 미리보기/렌더링합니다.

> 기존 `.blend` 파일을 자동으로 덮어쓰지 않습니다. 이미 생성된 씬에는 새 촬영 설정을 자동 재적용하지 않으므로 Blender에서 직접 편집하거나 새 컷에서 설정을 적용하세요.

## 2. 카메라 연출 기준

- **와이드(24mm 기본)**: 공간과 인물의 관계, 장소 소개, 군중과 전투 규모를 보여줄 때.
- **미디엄(35mm 기본)**: 대화, 상반신 동작, 두 인물의 상호작용.
- **클로즈업(50mm 기본)**: 표정, 손, 소품, 감정의 전환.
- **인물 클로즈업(85mm 기본)**: 얼굴 중심의 감정 연기.

앵글은 피사체와 카메라의 높이 차이로 구분합니다. 로우 앵글은 인물의 위압감, 하이 앵글은 취약함이나 공간 관계를 강조할 때 사용합니다. 더치 앵글은 불안정한 상황에 제한적으로 사용합니다.

현재 패널의 카메라 움직임은 Blender 카메라 위치 키프레임으로 구현됩니다. 복잡한 곡선 이동, 핸드헬드, 크레인, 정교한 오비트는 Blender Graph Editor에서 보정할 수 있습니다.

## 3. 조명과 명암

기본 씬은 Key / Fill / Rim의 3점 조명 구조를 사용합니다.

- **Key**: 주광. 얼굴과 주요 피사체의 형태를 만듭니다.
- **Fill**: 보조광. Key가 만든 그림자의 어두움을 조절합니다.
- **Rim**: 역광/윤곽광. 배경과 피사체를 분리합니다.
- **Shadow softness**: Area Light 크기로 그림자 경계를 부드럽게 조절합니다.

각 조명의 위치·색·세기와 배경광은 Blender에서 추가 조정할 수 있습니다. 촬영 감독 패널의 노출, 감마, 대비, 채도는 씬 전체에 적용됩니다.

## 4. 색감 프리셋의 성격

- **Neutral**: 후반 색보정의 기준이 되는 중립 톤.
- **Film Noir**: 채도를 낮추고 대비를 높이는 흑백/누아르 지향.
- **Teal & Orange**: 그림자에 청록, 중간톤과 하이라이트에 따뜻한 색을 주는 분리 색조.
- **Warm Cinema**: 따뜻한 조명과 피부톤을 강조.
- **Cold Thriller**: 차가운 그림자와 낮은 채도의 긴장감.

프리셋은 출발점입니다. 실제 장면의 조명, 재질, 디스플레이와 렌더 엔진에 따라 결과가 달라지므로 미리보기 후 조정하세요.

## 5. 무료/유료 의존성

| 기능 | 현재 경로 | 비용 및 제한 |
|---|---|---|
| Blender 3D 카메라·조명·재질·렌더 | 로컬 Blender | 무료 오픈소스. PC 성능과 렌더 시간 필요 |
| FFmpeg 합성·인코딩 | 로컬 FFmpeg | 무료 오픈소스 |
| Wan 2.2 영상 생성 | ComfyUI + Google Colab 노트북 | 모델/코드는 공개 경로. 무료 Colab GPU는 할당량·세션 제한 |
| LTX-Video 로컬 생성 | 별도 로컬 GPU 환경 | 공개 가중치 기반. VRAM·모델 라이선스 조건 확인 필요 |
| Gemini TTS | `GEMINI_API_KEY` 기반 API | 외부 API이며 무료 사용이 보장되지 않음 |
| Piper 로컬 TTS | 설치한 Piper 실행 파일 + 사용자 음성 모델 | 오프라인 무료 실행 가능. 모델 다운로드/라이선스 확인 필요 |
| 직접 녹음 | 친구/성우 음성 파일 가져오기 | API 비용 없음. 녹음 및 편집은 직접 수행 |

**유료 기능을 무단 우회하거나 API 요금 제한을 회피하지 않습니다.** 대신 공식 무료 모델, 로컬 오픈소스 도구, 직접 녹음으로 대체합니다.

### 현재 무료로 진행하는 방법

1. 영상은 Blender 로컬 렌더 또는 저장소의 Wan 2.2 Colab 경로를 사용합니다.
2. 음성 엔진에서 **Piper 로컬 (무료·오프라인)**을 선택합니다.
3. Piper 실행 파일과 한국어 음성 모델을 설치한 뒤 환경변수를 설정합니다.
4. Piper 모델이 준비되지 않았다면 **친구 녹음 넣기**로 WAV/MP3/M4A 등을 가져옵니다.
5. Gemini TTS는 선택 사항이며 API 키와 요금/사용량 조건을 확인한 뒤 사용합니다.
6. 최종 합성은 FFmpeg로 수행합니다.

### Piper 로컬 TTS 설치

Piper는 별도 실행 파일과 음성 모델이 필요합니다. 앱에 모델 가중치를 포함하지 않으며 자동으로 다운로드하지 않습니다.

1. Piper 설치 안내: https://github.com/OHF-Voice/piper1-gpl
2. 한국어 음성 모델을 내려받고 해당 모델의 사용·배포·상업적 이용 조건을 확인합니다.
3. Windows PowerShell에서 환경변수를 설정합니다.

```powershell
$env:PIPER_BIN = "C:\\tools\\piper\\piper.exe"
$env:PIPER_MODEL = "C:\\tools\\piper\\ko_KR-model.onnx"
python studio/app.py saseok_studio_project.json
```

4. Studio의 음성 엔진에서 **Piper 로컬 (무료·오프라인)**을 선택하고 **선택 대사 AI 생성**을 누릅니다.

Piper는 외부 API 호출 없이 로컬에서 음성을 생성합니다. 다만 한국어 모델의 자연스러움, 감정 연기, 캐릭터별 음색 제어는 Gemini TTS와 다를 수 있습니다. Piper 모델의 라이선스는 Piper 코드 라이선스와 별개일 수 있으므로 모델별로 확인하세요.

## 6. 수동 Blender 편집 도움말

촬영 감독 패널보다 더 정밀한 조정이 필요하면 다음 항목을 사용합니다.

1. **Blender에서 편집**을 누릅니다.
2. 카메라 선택 → Camera Properties → Focal Length에서 렌즈를 조정합니다.
3. 카메라 선택 → Depth of Field를 켜고 Focus Object 또는 Focus Distance, F-Stop을 조정합니다.
4. 조명 선택 → Light Properties에서 Power, Color, Size를 조정합니다.
5. Render Properties에서 EEVEE 또는 Cycles를 선택합니다.
6. Render Properties → Color Management에서 View Transform, Look, Exposure, Gamma를 확인합니다.
7. 카메라/조명 위치 옆의 키프레임 버튼을 눌러 시작·종료 프레임을 지정합니다.
8. Graph Editor에서 키프레임 보간과 이동 곡선을 조정합니다.
9. Ctrl+S로 저장한 뒤 Studio에서 미리보기를 다시 생성합니다.

공식 문서:
- Blender 카메라: https://docs.blender.org/manual/en/latest/render/cameras.html
- Blender 조명: https://docs.blender.org/manual/en/latest/render/lights/index.html
- Blender 색 관리: https://docs.blender.org/manual/en/latest/render/color_management.html
- FFmpeg: https://ffmpeg.org/documentation.html
- ComfyUI: https://docs.comfy.org/

## 7. 검증

프로젝트 루트에서 다음 테스트를 실행합니다.

```bash
PYTHONPATH=studio python -m unittest studio.test_director_settings
PYTHONPATH=studio python -m unittest studio.test_blender_3d
```

실제 Blender 렌더 검증은 Blender가 설치된 환경에서 실행해야 합니다. GPU가 없는 환경에서도 설정 저장과 JSON 검증 테스트는 실행할 수 있습니다.

## 8. 현재 한계와 후속 개선 후보

- 촬영 감독 패널은 Blender 기반 3D 컷에 적용됩니다. 기존 AI 생성 컷에 Blender 카메라 값을 직접 강제하는 기능은 아닙니다.
- AI 영상의 카메라 지시는 기존 프롬프트 경로를 사용합니다. Wan Fun Camera Control의 별도 노드 워크플로는 현재 기본 생성 버튼에 연결되어 있지 않습니다.
- 패널에서 설정한 색감은 Blender 렌더에 적용됩니다. 이미 생성된 AI MP4에 대한 별도 색보정 UI는 후속 작업 대상입니다.
- 현재 색온도는 장면 광원 색상에 적용되는 근사치이며, 물리 기반 화이트밸런스 컨트롤과 동일하지 않습니다.
- 샷 크기는 카메라 거리를 조정하는 간단한 구도 프리셋입니다. 실제 피사체 크기와 장면 규모에 맞춰 Blender에서 미세 조정해야 합니다.
