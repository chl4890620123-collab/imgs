from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QProcess, QTimer
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
    QCheckBox, QDoubleSpinBox, QGroupBox, QLineEdit, QMainWindow, QMessageBox,
    QPushButton, QScrollArea, QSlider, QSpinBox, QTableWidget, QTableWidgetItem, QTextEdit,
    QVBoxLayout, QWidget,
)

from audio import prepare_recording
from gemini_tts import GeminiTTS
from project import StudioProject
from render import render
from generation_plan import build_plan, plan_text
from video_recipe import PRESETS, RecipeStore, apply_preset
from prompt_engine import apply_plan, plan_instruction
from inference import available_backends
from performance import choose_generation_shots, performance_plan_text
from ltx_runner import available as ltx_available, build_job, finalize_job
from remote_jobs import RemoteQueue, default_queue_root
from performance_report import report_text as colab_performance_report
from quality_review import regeneration_plan
from shortform.quality import QUALITY_PRESETS
from shortform.quality_pipeline import analyze_quality_shortform, run_quality_shortform_pipeline
from shortform.transcription import faster_whisper_available
from director_settings import apply_director_settings, default_director_settings, SHOT_SIZES, ANGLES, MOVEMENTS, COLOR_LOOKS
from blender_3d import (
    blender_executable, init_workspace, add_model_asset, open_native_scene,
    attach_start_frame, workspace as blender_workspace,
)


class StudioWindow(QMainWindow):
    def __init__(self, project_path: Path):
        super().__init__()
        self.project_path = project_path
        self.project_dir = project_path.parent
        self.project = StudioProject.load(project_path)
        self.recipe_store = RecipeStore(self.project_dir / "saseok_video_recipes.json")
        self.remote_queue_path = default_queue_root(self.project_dir)
        self.setWindowTitle("Saseok Studio — 사석 제작 편집기")
        self.resize(1450, 850)
        self._build_ui()
        self.refresh_table()
        if self.character.count():
            self.load_profile(self.character.currentText())
        self.remote_timer = QTimer(self)
        self.remote_timer.setInterval(5000)
        self.remote_timer.timeout.connect(lambda: self.refresh_remote_queue(silent=True))
        self.remote_timer.start()
        self.refresh_remote_queue(silent=True)

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)

        left = QVBoxLayout()
        left.addWidget(QLabel("대사 / 음성 트랙"))
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["ID", "장면", "인물", "대사", "소스", "녹음"])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.itemSelectionChanged.connect(self.on_line_selected)
        left.addWidget(self.table)
        buttons = QHBoxLayout()
        for label, fn in [
            ("친구 녹음 넣기", self.import_recording),
            ("선택 대사 AI 생성", self.generate_ai),
            ("선택 대사 음소거", self.mute_line),
            ("자동 선택으로 복구", self.restore_line),
        ]:
            b = QPushButton(label)
            b.clicked.connect(fn)
            buttons.addWidget(b)
        left.addLayout(buttons)
        layout.addLayout(left, 3)

        right = QVBoxLayout()
        form = QFormLayout()
        self.character = QComboBox()
        self.character.addItems(sorted(self.project.characters))
        self.character.currentTextChanged.connect(self.load_profile)
        form.addRow("성우/캐릭터", self.character)

        self.mode = QComboBox()
        self.mode.addItems(["ai", "external", "muted"])
        form.addRow("기본 음성 소스", self.mode)

        self.tts_provider = QComboBox()
        self.tts_provider.addItem("Gemini API (유료/사용량 제한 확인)", "gemini")
        self.tts_provider.addItem("Piper 로컬 (무료·오프라인)", "piper")
        form.addRow("음성 엔진", self.tts_provider)

        self.model = QComboBox()
        self.model.addItems(["gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"])
        form.addRow("Gemini TTS 모델", self.model)

        self.voice = QLineEdit()
        form.addRow("Voice 이름", self.voice)

        self.sliders = {}
        for key, title in [
            ("age", "나이 느낌"),
            ("pitch", "음역"),
            ("speed", "말 속도"),
            ("emotion", "감정 강도"),
            ("power", "발성 힘"),
            ("distance", "거리감"),
        ]:
            row = QHBoxLayout()
            slider = QSlider(Qt.Horizontal)
            slider.setRange(0, 100)
            value = QLabel("50")
            slider.valueChanged.connect(lambda v, lab=value: lab.setText(str(v)))
            row.addWidget(slider)
            row.addWidget(value)
            self.sliders[key] = slider
            form.addRow(title, row)

        self.direction = QTextEdit()
        self.direction.setPlaceholderText("예: 낮고 차분하지만 피로가 묻어남. 끝음을 과장하지 않음.")
        self.direction.setMaximumHeight(100)
        form.addRow("목소리 방향", self.direction)
        right.addLayout(form)

        save = QPushButton("이 설정을 캐릭터 기본값으로 저장")
        save.clicked.connect(self.save_profile)
        right.addWidget(save)

        for label, mode in [
            ("이 캐릭터 AI 음성 전체 끄기", "muted"),
            ("이 캐릭터를 친구 녹음 우선으로", "external"),
            ("이 캐릭터를 AI 성우로 복구", "ai"),
        ]:
            b = QPushButton(label)
            b.clicked.connect(lambda _=False, m=mode: self._set_character_mode(m))
            right.addWidget(b)

        prompt_box = QGroupBox("감독 프롬프트")
        prompt_layout = QVBoxLayout(prompt_box)
        self.director_prompt = QTextEdit()
        self.director_prompt.setPlaceholderText(
            "예: 장면 9에서 리아가 더 빠르게 진우를 밀치고, 카메라는 낮은 각도로 따라가. "
            "캐릭터 일관성 90, 선명도 75, 1080p. 서진우는 친구 녹음으로."
        )
        self.director_prompt.setMaximumHeight(110)
        prompt_layout.addWidget(self.director_prompt)

        prompt_buttons = QHBoxLayout()
        preview_prompt = QPushButton("변경 미리보기")
        preview_prompt.clicked.connect(self.preview_director_prompt)
        prompt_buttons.addWidget(preview_prompt)
        apply_prompt = QPushButton("프롬프트 적용")
        apply_prompt.clicked.connect(self.apply_director_prompt)
        prompt_buttons.addWidget(apply_prompt)
        prompt_layout.addLayout(prompt_buttons)
        right.addWidget(prompt_box)

        video_box = QGroupBox("영상 생성 — 쉬운 모드")
        video_layout = QFormLayout(video_box)

        self.video_scene = QComboBox()
        for scene in self.project.scenes:
            self.video_scene.addItem(f"{scene.id:02d}. {scene.title}", scene.id)
        self.video_scene.currentIndexChanged.connect(self.load_video_recipe)
        self.video_scene.currentIndexChanged.connect(self.refresh_shot_combo)
        video_layout.addRow("장면", self.video_scene)

        self.video_shot = QComboBox()
        video_layout.addRow("컷", self.video_shot)

        self.video_preset = QComboBox()
        for key in ("high", "fast", "cinematic"):
            self.video_preset.addItem(PRESETS[key]["label"], key)
        self.video_preset.currentIndexChanged.connect(self.apply_video_preset)
        video_layout.addRow("품질", self.video_preset)

        self.call_budget = QSpinBox()
        self.call_budget.setRange(1, 6)
        video_layout.addRow("AI 호출 예산/장면", self.call_budget)

        self.advanced_video = QGroupBox("고급 설정")
        self.advanced_video.setCheckable(True)
        self.advanced_video.setChecked(False)
        advanced = QFormLayout(self.advanced_video)

        self.video_backend = QComboBox()
        self.video_backend.addItems([x.key for x in available_backends("KR")])
        advanced.addRow("추론 엔진", self.video_backend)

        self.video_width = QSpinBox()
        self.video_width.setRange(320, 1920)
        self.video_width.setSingleStep(32)
        self.video_height = QSpinBox()
        self.video_height.setRange(192, 1080)
        self.video_height.setSingleStep(8)
        size_row = QHBoxLayout()
        size_row.addWidget(self.video_width)
        size_row.addWidget(QLabel("×"))
        size_row.addWidget(self.video_height)
        advanced.addRow("생성 해상도", size_row)

        self.video_duration = QDoubleSpinBox()
        self.video_duration.setRange(2.0, 20.0)
        self.video_duration.setSingleStep(0.5)
        self.video_duration.setSuffix("초")
        advanced.addRow("한 번 생성 길이", self.video_duration)

        self.video_steps = QSpinBox()
        self.video_steps.setRange(4, 50)
        advanced.addRow("추론 Steps", self.video_steps)

        self.video_guidance = QDoubleSpinBox()
        self.video_guidance.setRange(1.0, 12.0)
        self.video_guidance.setSingleStep(0.1)
        advanced.addRow("Guidance", self.video_guidance)

        self.video_seed = QSpinBox()
        self.video_seed.setRange(0, 2147483647)
        advanced.addRow("Seed", self.video_seed)

        self.motion_strength = QSlider(Qt.Horizontal)
        self.motion_strength.setRange(0, 100)
        advanced.addRow("동작 강도", self.motion_strength)

        self.character_lock = QSlider(Qt.Horizontal)
        self.character_lock.setRange(0, 100)
        advanced.addRow("캐릭터 일관성", self.character_lock)

        self.camera_prompt = QLineEdit()
        advanced.addRow("카메라 지시", self.camera_prompt)

        self.video_negative = QTextEdit()
        self.video_negative.setMaximumHeight(70)
        advanced.addRow("네거티브", self.video_negative)

        self.post_upscale = QCheckBox("로컬 업스케일")
        self.post_interpolation = QCheckBox("프레임 보간")
        post_row = QHBoxLayout()
        post_row.addWidget(self.post_upscale)
        post_row.addWidget(self.post_interpolation)
        advanced.addRow("후처리", post_row)

        video_layout.addRow(self.advanced_video)

        video_buttons = QHBoxLayout()
        save_video = QPushButton("영상 설정 저장")
        save_video.clicked.connect(self.save_video_recipe)
        video_buttons.addWidget(save_video)
        show_plan = QPushButton("호출 계획 보기")
        show_plan.clicked.connect(self.show_generation_plan)
        video_buttons.addWidget(show_plan)
        video_layout.addRow(video_buttons)

        motion_buttons = QHBoxLayout()
        performance = QPushButton("연기 타임라인 보기")
        performance.clicked.connect(self.show_performance_plan)
        motion_buttons.addWidget(performance)
        self.generate_shot_button = QPushButton("선택 컷 LTX 생성")
        self.generate_shot_button.clicked.connect(self.generate_selected_shot)
        motion_buttons.addWidget(self.generate_shot_button)
        video_layout.addRow(motion_buttons)

        remote_box = QGroupBox("Colab GPU 백그라운드")
        remote_layout = QFormLayout(remote_box)

        queue_row = QHBoxLayout()
        self.remote_queue_path_edit = QLineEdit(str(self.remote_queue_path))
        queue_row.addWidget(self.remote_queue_path_edit)
        choose_queue = QPushButton("폴더 선택")
        choose_queue.clicked.connect(self.choose_remote_queue_root)
        queue_row.addWidget(choose_queue)
        remote_layout.addRow("공유 큐 폴더", queue_row)

        self.remote_status_label = QLabel("워커 확인 중…")
        remote_layout.addRow("워커", self.remote_status_label)

        remote_buttons = QHBoxLayout()
        submit_remote = QPushButton("선택 컷 Colab 큐 등록")
        submit_remote.clicked.connect(self.submit_colab_shot)
        remote_buttons.addWidget(submit_remote)
        submit_scene = QPushButton("장면 우선 컷 일괄 등록")
        submit_scene.clicked.connect(self.submit_colab_scene)
        remote_buttons.addWidget(submit_scene)
        submit_project = QPushButton("전체 프로젝트 예산 자동 등록")
        submit_project.clicked.connect(self.submit_colab_project_budgeted)
        remote_buttons.addWidget(submit_project)
        refresh_remote = QPushButton("상태 새로고침")
        refresh_remote.clicked.connect(lambda: self.refresh_remote_queue(silent=False))
        remote_buttons.addWidget(refresh_remote)
        remote_layout.addRow(remote_buttons)

        remote_quality = QHBoxLayout()
        regenerate = QPushButton("불량 컷만 재생성")
        regenerate.clicked.connect(self.submit_bad_shots)
        remote_quality.addWidget(regenerate)
        perf_report = QPushButton("성능 리포트")
        perf_report.clicked.connect(self.show_colab_performance)
        remote_quality.addWidget(perf_report)
        remote_layout.addRow(remote_quality)

        remote_manage = QHBoxLayout()
        retry_remote = QPushButton("실패 작업 재시도")
        retry_remote.clicked.connect(self.retry_remote_shot)
        remote_manage.addWidget(retry_remote)
        cancel_remote = QPushButton("원격 작업 취소")
        cancel_remote.clicked.connect(self.cancel_remote_shot)
        remote_manage.addWidget(cancel_remote)
        remote_layout.addRow(remote_manage)

        video_layout.addRow(remote_box)

        right.addWidget(video_box)
        # Keep the beginner UI simple: the full native Blender editor opens on demand.
        model_box = QGroupBox("3D 모델링 — 실제 Blender 편집")
        model_box.setCheckable(True)
        model_box.setChecked(False)
        model_layout = QVBoxLayout(model_box)
        self.model_status = QLabel("GLB/FBX/OBJ 모델 불러오기 · 변형/재질/리깅/애니메이션 자유 편집")
        self.model_status.setWordWrap(True)
        model_layout.addWidget(self.model_status)

        director_box = QGroupBox("촬영 감독 — 카메라 · 조명 · 색채 · 명암 (무료 로컬)")
        director_form = QFormLayout(director_box)
        self.director_shot_size = QComboBox()
        for key, item in SHOT_SIZES.items():
            self.director_shot_size.addItem(item["label"], key)
        director_form.addRow("샷 크기", self.director_shot_size)
        self.director_angle = QComboBox()
        for key, item in ANGLES.items():
            self.director_angle.addItem(item["label"], key)
        director_form.addRow("카메라 앵글", self.director_angle)
        self.director_movement = QComboBox()
        for key, label in MOVEMENTS.items():
            self.director_movement.addItem(label, key)
        director_form.addRow("카메라 움직임", self.director_movement)
        self.director_lens = QDoubleSpinBox()
        self.director_lens.setRange(10, 200)
        self.director_lens.setValue(35)
        self.director_lens.setSuffix(" mm")
        director_form.addRow("렌즈 초점거리", self.director_lens)
        self.director_look = QComboBox()
        for key, item in COLOR_LOOKS.items():
            self.director_look.addItem(item["label"], key)
        director_form.addRow("색감 프리셋", self.director_look)
        self.director_exposure = QDoubleSpinBox()
        self.director_exposure.setRange(-5, 5)
        self.director_exposure.setSingleStep(0.1)
        director_form.addRow("노출(EV)", self.director_exposure)
        self.director_gamma = QDoubleSpinBox()
        self.director_gamma.setRange(0.1, 3)
        self.director_gamma.setSingleStep(0.05)
        self.director_gamma.setValue(1.0)
        director_form.addRow("감마", self.director_gamma)
        self.director_contrast = QDoubleSpinBox()
        self.director_contrast.setRange(0, 2)
        self.director_contrast.setSingleStep(0.05)
        self.director_contrast.setValue(1.0)
        director_form.addRow("명암 대비", self.director_contrast)
        self.director_saturation = QDoubleSpinBox()
        self.director_saturation.setRange(0, 2)
        self.director_saturation.setSingleStep(0.05)
        self.director_saturation.setValue(1.0)
        director_form.addRow("채도", self.director_saturation)
        self.director_temperature = QSpinBox()
        self.director_temperature.setRange(2000, 12000)
        self.director_temperature.setSingleStep(100)
        self.director_temperature.setValue(6500)
        self.director_temperature.setSuffix(" K")
        director_form.addRow("색온도", self.director_temperature)
        self.director_key_power = QDoubleSpinBox()
        self.director_key_power.setRange(0, 100000)
        self.director_key_power.setValue(950)
        director_form.addRow("주광 세기", self.director_key_power)
        self.director_fill_power = QDoubleSpinBox()
        self.director_fill_power.setRange(0, 100000)
        self.director_fill_power.setValue(320)
        director_form.addRow("보조광 세기", self.director_fill_power)
        self.director_rim_power = QDoubleSpinBox()
        self.director_rim_power.setRange(0, 100000)
        self.director_rim_power.setValue(500)
        director_form.addRow("역광 세기", self.director_rim_power)
        self.director_shadow_softness = QDoubleSpinBox()
        self.director_shadow_softness.setRange(0.1, 100)
        self.director_shadow_softness.setValue(5)
        director_form.addRow("그림자 부드러움", self.director_shadow_softness)
        self.director_dof = QCheckBox("피사계 심도 사용")
        director_form.addRow("초점 효과", self.director_dof)
        self.director_focus = QDoubleSpinBox()
        self.director_focus.setRange(0.1, 1000)
        self.director_focus.setValue(6)
        director_form.addRow("초점 거리", self.director_focus)
        self.director_fstop = QDoubleSpinBox()
        self.director_fstop.setRange(0.1, 32)
        self.director_fstop.setValue(2.8)
        director_form.addRow("조리개(F-stop)", self.director_fstop)
        save_director = QPushButton("촬영 설정 저장 (씬 생성 전)")
        save_director.clicked.connect(self.save_director_settings)
        director_form.addRow(save_director)
        director_note = QLabel(
            "저장된 설정은 scene.json에 기록됩니다. 새 Blender 씬을 만들 때 적용되며, "
            "이미 .blend가 있으면 기존 씬을 덮어쓰지 않습니다."
        )
        director_note.setWordWrap(True)
        director_form.addRow(director_note)
        model_layout.addWidget(director_box)

        model_import_row = QHBoxLayout()
        for label, method in [
            ("3D 모델 가져오기", self.import_3d_model),
            ("선택 컷 3D 씬 만들기", self.create_3d_scene),
            ("Blender에서 편집", self.open_3d_editor),
        ]:
            button = QPushButton(label)
            button.clicked.connect(method)
            model_import_row.addWidget(button)
        model_layout.addLayout(model_import_row)
        model_render_row = QHBoxLayout()
        self.model_preview_button = QPushButton("첫 프레임 미리보기")
        self.model_preview_button.clicked.connect(self.preview_3d_scene)
        model_render_row.addWidget(self.model_preview_button)
        self.model_render_button = QPushButton("3D 24프레임씩 렌더")
        self.model_render_button.clicked.connect(self.render_3d_scene)
        model_render_row.addWidget(self.model_render_button)
        ref_button = QPushButton("3D → AI 시작화면")
        ref_button.clicked.connect(self.use_3d_start_frame)
        model_render_row.addWidget(ref_button)
        model_layout.addLayout(model_render_row)
        right.addWidget(model_box)

        if self.video_scene.count():
            self.refresh_shot_combo()
            self.load_video_recipe()

        shortform_box = QGroupBox("숏폼 공장 — 긴 영상 → 9:16")
        shortform_layout = QFormLayout(shortform_box)

        source_row = QHBoxLayout()
        self.shortform_source = QLineEdit()
        self.shortform_source.setPlaceholderText("긴 영상 MP4/MOV 파일 선택")
        source_row.addWidget(self.shortform_source)
        choose_shortform = QPushButton("영상 선택")
        choose_shortform.clicked.connect(self.choose_shortform_source)
        source_row.addWidget(choose_shortform)
        shortform_layout.addRow("원본 영상", source_row)

        self.shortform_count = QSpinBox()
        self.shortform_count.setRange(1, 10)
        self.shortform_count.setValue(3)
        shortform_layout.addRow("후보 개수", self.shortform_count)

        self.shortform_duration = QDoubleSpinBox()
        self.shortform_duration.setRange(6.0, 60.0)
        self.shortform_duration.setValue(30.0)
        self.shortform_duration.setSingleStep(1.0)
        self.shortform_duration.setSuffix("초")
        shortform_layout.addRow("숏폼 길이", self.shortform_duration)

        self.shortform_quality = QComboBox()
        for key in ("high", "cinematic", "preview"):
            preset = QUALITY_PRESETS[key]
            self.shortform_quality.addItem(preset.label, key)
        shortform_layout.addRow("출력 품질", self.shortform_quality)

        self.shortform_whisper = QCheckBox("Whisper 자막 + 의미 기반 후보 분석")
        self.shortform_whisper.setChecked(True)
        shortform_layout.addRow("AI 분석", self.shortform_whisper)

        self.shortform_whisper_model = QComboBox()
        self.shortform_whisper_model.addItems(["medium", "large-v3", "small"])
        self.shortform_whisper_model.setCurrentText("medium")
        shortform_layout.addRow("Whisper 모델", self.shortform_whisper_model)

        whisper_ok, whisper_detail = faster_whisper_available()
        self.shortform_dependency = QLabel(
            "Whisper 준비됨" if whisper_ok else "고품질 추가 설치 필요"
        )
        self.shortform_dependency.setToolTip(whisper_detail)
        shortform_layout.addRow("고품질 자막", self.shortform_dependency)

        shortform_buttons = QHBoxLayout()
        analyze_shortform = QPushButton("고품질 후보 분석")
        analyze_shortform.clicked.connect(self.analyze_shortform_source)
        shortform_buttons.addWidget(analyze_shortform)
        render_shortform = QPushButton("고품질 9:16 만들기")
        render_shortform.clicked.connect(self.render_shortform_source)
        shortform_buttons.addWidget(render_shortform)
        shortform_layout.addRow(shortform_buttons)

        self.shortform_result = QTextEdit()
        self.shortform_result.setReadOnly(True)
        self.shortform_result.setMaximumHeight(160)
        self.shortform_result.setPlaceholderText(
            "Whisper 의미 분석 → 피사체 보존 레이아웃 → 자막 → 음량 정규화 → 품질 검증"
        )
        shortform_layout.addRow("결과", self.shortform_result)

        right.addWidget(shortform_box)

        right.addStretch(1)
        export = QPushButton("현재 프로젝트 MP4 렌더")
        export.clicked.connect(self.export_video)
        right.addWidget(export)
        right_panel = QWidget()
        right_panel.setLayout(right)
        right_scroll = QScrollArea()
        right_scroll.setWidgetResizable(True)
        right_scroll.setWidget(right_panel)
        right_scroll.setMinimumWidth(440)
        layout.addWidget(right_scroll, 1)

    def import_3d_model(self):
        shot = self._current_shot()
        if shot is None:
            return QMessageBox.information(self, "3D", "컷을 먼저 선택하세요.")
        filename, _ = QFileDialog.getOpenFileName(
            self, "3D 모델 선택", str(self.project_dir),
            "3D model (*.glb *.gltf *.fbx *.obj)",
        )
        if not filename:
            return
        try:
            dest = add_model_asset(self.project_path, shot.id, Path(filename))
            self.model_status.setText(f"3D 모델 추가됨: {dest.name}. 이제 3D 씬을 생성하세요.")
        except Exception as exc:
            QMessageBox.critical(self, "3D 모델 가져오기 실패", str(exc))

    def _run_3d_action(self, action, extra=None):
        shot = self._current_shot()
        if shot is None:
            return QMessageBox.information(self, "3D", "컷을 먼저 선택하세요.")
        if not blender_executable():
            return QMessageBox.warning(
                self, "Blender 설치 필요",
                "Blender 4.5 이상을 설치하거나 SASEOK_BLENDER에 Blender 실행파일 경로를 설정하세요.",
            )
        if getattr(self, "_active_3d_process", None) is not None:
            if self._active_3d_process.state() != QProcess.NotRunning:
                return QMessageBox.information(self, "3D 렌더", "진행 중인 3D 작업이 끝난 뒤 다시 시도하세요.")
        self._active_3d_shot = shot.id
        self._active_3d_action = action
        proc = QProcess(self)
        self._active_3d_process = proc
        proc.setWorkingDirectory(str(self.project_dir))
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.finished.connect(self._on_3d_finished)
        proc.errorOccurred.connect(
            lambda _err: self.model_status.setText("3D 실행 오류: " + proc.errorString())
        )
        self.model_render_button.setEnabled(False)
        self.model_preview_button.setEnabled(False)
        self.model_status.setText(f"{shot.id} / 3D {action} 처리 중…")
        cmd = [
            str(Path(__file__).with_name("blender_3d.py")), action,
            "--project", str(self.project_path),
            "--shot", shot.id,
        ] + list(extra or [])
        proc.start(sys.executable, cmd)

    def save_director_settings(self):
        shot = self._current_shot()
        if shot is None:
            return QMessageBox.information(self, "촬영 감독", "컷을 먼저 선택하세요.")
        try:
            scene_path = init_workspace(self.project_path, shot.id)
            look = COLOR_LOOKS[str(self.director_look.currentData())]
            settings = default_director_settings()
            settings.update({
                "shot_size": str(self.director_shot_size.currentData()),
                "angle": str(self.director_angle.currentData()),
                "movement": str(self.director_movement.currentData()),
                "lens_mm": self.director_lens.value(),
                "color_look": str(self.director_look.currentData()),
                "exposure": self.director_exposure.value(),
                "gamma": self.director_gamma.value(),
                "contrast": self.director_contrast.value() * look["contrast"],
                "saturation": self.director_saturation.value() * look["saturation"],
                "temperature": self.director_temperature.value(),
                "key_light_energy": self.director_key_power.value(),
                "fill_light_energy": self.director_fill_power.value(),
                "rim_light_energy": self.director_rim_power.value(),
                "shadow_softness": self.director_shadow_softness.value(),
                "depth_of_field": self.director_dof.isChecked(),
                "focus_distance": self.director_focus.value(),
                "f_stop": self.director_fstop.value(),
            })
            if (scene_path.parent / "scene.blend").exists():
                return QMessageBox.warning(
                    self, "기존 Blender 씬",
                    "이미 .blend 파일이 있습니다. 기존 작업을 보호하기 위해 자동 덮어쓰지 않습니다. "
                    "Blender에서 직접 수정하거나 새 컷에서 설정을 적용하세요."
                )
            apply_director_settings(scene_path, settings)
            self.model_status.setText(f"촬영 설정 저장됨: {scene_path}")
            QMessageBox.information(self, "촬영 설정", "카메라·색채 설정을 저장했습니다. 이제 '선택 컷 3D 씬 만들기'를 실행하세요.")
        except Exception as exc:
            QMessageBox.critical(self, "촬영 설정 저장 실패", str(exc))

    def create_3d_scene(self):
        shot = self._current_shot()
        if shot is None:
            return QMessageBox.information(self, "3D", "컷을 먼저 선택하세요.")
        try:
            init_workspace(self.project_path, shot.id)
            folder = blender_workspace(self.project_dir, shot.id)
            if (folder / "scene.blend").exists():
                return QMessageBox.information(self, "3D 씬 존재", "기존 .blend 파일을 유지합니다. Blender에서 열어 편집하세요.")
        except Exception as exc:
            return QMessageBox.critical(self, "3D 초기화 실패", str(exc))
        self._run_3d_action("build")

    def open_3d_editor(self):
        shot = self._current_shot()
        if shot is None:
            return QMessageBox.information(self, "3D", "컷을 먼저 선택하세요.")
        try:
            path = open_native_scene(self.project_path, shot.id)
            self.model_status.setText(f"Blender 실행: {path.name}. 편집 후 Ctrl+S로 저장하세요.")
        except Exception as exc:
            QMessageBox.warning(self, "3D 편집 불가", str(exc))

    def preview_3d_scene(self):
        self._run_3d_action("preview")

    def render_3d_scene(self):
        self._run_3d_action("render", ["--chunk", "24"])

    def use_3d_start_frame(self):
        shot = self._current_shot()
        if shot is None:
            return QMessageBox.information(self, "3D", "컷을 먼저 선택하세요.")
        try:
            path = attach_start_frame(self.project_path, shot.id)
            self.recipe_store.load()
            self.load_video_recipe()
            self.model_status.setText(f"AI 시작 이미지 설정됨: {path.name}")
        except Exception as exc:
            QMessageBox.warning(self, "AI 참조 설정 실패", str(exc))

    def _on_3d_finished(self, exit_code, _exit_status):
        proc = self._active_3d_process
        self.model_render_button.setEnabled(True)
        self.model_preview_button.setEnabled(True)
        output = bytes(proc.readAllStandardOutput()).decode("utf-8", errors="replace")
        shot_id = self._active_3d_shot
        action = self._active_3d_action
        if exit_code != 0:
            self.model_status.setText(f"3D {action} 실패. 진행 기록 확인 필요.")
            return QMessageBox.critical(self, "3D 실행 실패", output[-3500:] or "Blender 실행 실패")
        try:
            import json
            result_line = next(
                line for line in reversed(output.splitlines()) if line.startswith('{"result":')
            )
            result = json.loads(result_line)["result"]
            if action == "render":
                self.project = StudioProject.load(self.project_path)
                self.refresh_shot_combo()
                self.model_status.setText(
                    f"{shot_id}: {result['rendered_frames']}/{result['total_frames']}프레임. "
                    + ("완성 MP4를 타임라인에 연결했습니다." if result["ready"]
                       else "저장 완료. 같은 버튼으로 이어서 렌더할 수 있습니다.")
                )
            elif action == "preview":
                self.model_status.setText(f"{shot_id}: 미리보기 이미지 생성됨. {result}")
            else:
                self.model_status.setText(f"{shot_id}: Blender 편집 파일 생성됨. 이제 Blender에서 여세요.")
        except (StopIteration, ValueError, KeyError, TypeError) as exc:
            self.model_status.setText(f"3D 작업 완료, 응답 확인 필요: {str(exc)}")
        finally:
            self._active_3d_process = None

    def choose_shortform_source(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "숏폼 원본 영상 선택",
            str(self.project_dir),
            "Video (*.mp4 *.mov *.mkv *.webm *.avi);;All files (*)",
        )
        if path:
            self.shortform_source.setText(path)

    def _shortform_source_path(self) -> Path:
        value = self.shortform_source.text().strip()
        if not value:
            raise ValueError("먼저 원본 영상을 선택하세요.")
        source = Path(value).expanduser().resolve()
        if not source.exists() or not source.is_file():
            raise FileNotFoundError(source)
        return source

    def analyze_shortform_source(self):
        try:
            source = self._shortform_source_path()
            use_whisper = self.shortform_whisper.isChecked()
            result = analyze_quality_shortform(
                source,
                num_highlights=self.shortform_count.value(),
                target_duration_sec=self.shortform_duration.value(),
                use_whisper=use_whisper,
                whisper_model=self.shortform_whisper_model.currentText(),
                language="ko",
                strict_transcript=use_whisper,
            )
        except Exception as e:
            self.shortform_result.setPlainText(str(e))
            return QMessageBox.critical(self, "고품질 숏폼 분석 실패", str(e))

        lines = [
            f"분석 방식: {result['method']}",
            f"원본: {source.name}",
            f"Whisper: {'사용' if result['transcript_available'] else '미사용'}",
            "",
        ]
        for i, row in enumerate(result["candidates"], 1):
            item = row["highlight"]
            text = row.get("text") or ""
            preview = text[:48] + ("…" if len(text) > 48 else "")
            lines.append(
                f"{i}. {item['start']:.1f}s ~ {item['end']:.1f}s "
                f"/ 점수 {item['score']:.2f} / {row['layout']['mode']}"
            )
            if preview:
                lines.append(f"   {preview}")
        self.shortform_result.setPlainText("\n".join(lines))

    def render_shortform_source(self):
        try:
            source = self._shortform_source_path()
            quality = str(self.shortform_quality.currentData() or "high")
            output_dir = self.project_dir / "media" / "shorts-quality" / source.stem
            use_whisper = self.shortform_whisper.isChecked()
            result = run_quality_shortform_pipeline(
                source,
                output_dir,
                num_highlights=self.shortform_count.value(),
                target_duration_sec=self.shortform_duration.value(),
                quality=quality,
                use_whisper=use_whisper,
                whisper_model=self.shortform_whisper_model.currentText(),
                language="ko",
                strict_transcript=use_whisper,
            )
        except Exception as e:
            self.shortform_result.setPlainText(str(e))
            return QMessageBox.critical(self, "고품질 숏폼 렌더 실패", str(e))

        lines = [
            f"완료: {result['count']}개 / {result['quality']}",
            f"분석 방식: {result['method']}",
            f"저장 폴더: {result['output_dir']}",
            "",
        ]
        for item in result["outputs"]:
            h = item["highlight"]
            inspect = item["inspection"]
            lines.append(
                f"{item['index']}. {Path(item['file']).name} "
                f"({h['start']:.1f}s ~ {h['end']:.1f}s) "
                f"{inspect['width']}x{inspect['height']} / {item['layout']['mode']}"
            )
        self.shortform_result.setPlainText("\n".join(lines))
        QMessageBox.information(
            self,
            "고품질 숏폼 렌더 완료",
            f"{result['count']}개 생성 완료\n{result['output_dir']}",
        )

    def selected_line(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        line_id = self.table.item(rows[0].row(), 0).text()
        return next((x for x in self.project.dialogue if x.id == line_id), None)

    def source_text(self, line):
        profile = self.project.profile(line.character)
        mode = line.source_override or profile.mode
        if mode == "muted":
            return "음소거"
        if mode == "external":
            return "친구 녹음" if line.external_audio and (self.project_dir / line.external_audio).exists() else "친구 녹음 필요"
        return "AI" if line.ai_audio and (self.project_dir / line.ai_audio).exists() else "AI 생성 필요"

    def refresh_table(self):
        self.table.setRowCount(len(self.project.dialogue))
        for r, line in enumerate(self.project.dialogue):
            vals = [
                line.id,
                str(line.scene_id),
                line.character,
                line.text,
                self.source_text(line),
                "있음" if line.external_audio and (self.project_dir / line.external_audio).exists() else "-",
            ]
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(v))
        self.table.resizeColumnsToContents()

    def load_profile(self, name):
        if not name:
            return
        p = self.project.profile(name)
        self.mode.setCurrentText(p.mode)
        self.model.setCurrentText(p.model)
        self.voice.setText(p.voice_name)
        for k, slider in self.sliders.items():
            slider.setValue(getattr(p, k))
        self.direction.setPlainText(p.direction)

    def save_profile(self):
        name = self.character.currentText()
        p = self.project.profile(name)
        p.mode = self.mode.currentText()
        p.model = self.model.currentText()
        p.voice_name = self.voice.text().strip() or "Kore"
        for k, slider in self.sliders.items():
            setattr(p, k, slider.value())
        p.direction = self.direction.toPlainText().strip()
        self.project.save(self.project_path)
        self.refresh_table()

    def import_recording(self):
        line = self.selected_line()
        if not line:
            return QMessageBox.information(self, "선택", "대사를 먼저 선택하세요.")
        src, _ = QFileDialog.getOpenFileName(
            self, "친구 녹음 선택", "", "Audio (*.wav *.mp3 *.m4a *.aac *.flac)"
        )
        if not src:
            return
        dst = self.project_dir / (line.external_audio or f"media/audio/actors/{line.character}/{line.id}.wav")
        try:
            prepare_recording(src, dst)
        except Exception as e:
            return QMessageBox.critical(self, "오디오 처리 실패", str(e))
        line.external_audio = str(dst.relative_to(self.project_dir)).replace("\\", "/")
        line.source_override = "external"
        self.project.save(self.project_path)
        self.refresh_table()

    def generate_ai(self):
        line = self.selected_line()
        if not line:
            return QMessageBox.information(self, "선택", "대사를 먼저 선택하세요.")
        self.save_profile()
        p = self.project.profile(line.character)
        out = self.project_dir / (line.ai_audio or f"media/audio/ai/{line.character}/{line.id}.wav")
        try:
            provider = str(self.tts_provider.currentData() or "gemini")
            if provider == "piper":
                PiperTTS().generate(line, p, out)
            else:
                GeminiTTS().generate(line, p, out)
        except Exception as e:
            return QMessageBox.critical(self, "TTS 실패", str(e))
        line.ai_audio = str(out.relative_to(self.project_dir)).replace("\\", "/")
        line.source_override = "ai"
        self.project.save(self.project_path)
        self.refresh_table()

    def mute_line(self):
        line = self.selected_line()
        if line:
            line.source_override = "muted"
            self.project.save(self.project_path)
            self.refresh_table()

    def restore_line(self):
        line = self.selected_line()
        if line:
            line.source_override = None
            self.project.save(self.project_path)
            self.refresh_table()

    def _set_character_mode(self, mode):
        p = self.project.profile(self.character.currentText())
        p.mode = mode
        self.project.save(self.project_path)
        self.load_profile(self.character.currentText())
        self.refresh_table()

    def on_line_selected(self):
        line = self.selected_line()
        if line and line.character != self.character.currentText():
            self.character.setCurrentText(line.character)

    def preview_director_prompt(self):
        text = self.director_prompt.toPlainText().strip()
        if not text:
            return QMessageBox.information(self, "감독 프롬프트", "지시 내용을 입력하세요.")
        plan = plan_instruction(text, self.project, current_scene_id=self._current_scene_id())
        QMessageBox.information(
            self,
            "변경 미리보기",
            plan.text() + "\n\n원문 지시는 장면 생성 프롬프트에 그대로 보존됩니다.",
        )

    def apply_director_prompt(self):
        text = self.director_prompt.toPlainText().strip()
        if not text:
            return QMessageBox.information(self, "감독 프롬프트", "지시 내용을 입력하세요.")
        plan = plan_instruction(text, self.project, current_scene_id=self._current_scene_id())
        changed = apply_plan(plan, self.project, self.project_path, self.recipe_store)
        self.refresh_table()
        self.load_video_recipe()
        QMessageBox.information(
            self,
            "프롬프트 적용 완료",
            ("\n".join(changed) if changed else "장면 생성 지시를 저장했습니다."),
        )

    def _current_scene_id(self) -> int:
        value = self.video_scene.currentData()
        return int(value) if value is not None else 1

    def refresh_shot_combo(self):
        self.video_shot.clear()
        icons = {
            "pending": "·",
            "queued": "◷",
            "generating": "▶",
            "ready": "✓",
            "failed": "!",
        }
        for shot in self.project.scene_shots(self._current_scene_id()):
            state = "ready" if shot.visual else shot.generation_status
            status = icons.get(state, "·")
            self.video_shot.addItem(
                f"{status} {shot.id}  {shot.start:.1f}-{shot.start + shot.duration:.1f}s",
                shot.id,
            )

    def _current_shot(self):
        shot_id = self.video_shot.currentData()
        if not shot_id:
            return None
        try:
            return self.project.shot(str(shot_id))
        except KeyError:
            return None

    def _remote_queue(self) -> RemoteQueue:
        value = self.remote_queue_path_edit.text().strip()
        if not value:
            raise ValueError("Colab 공유 큐 폴더를 선택하세요.")
        return RemoteQueue(Path(value))

    def choose_remote_queue_root(self):
        folder = QFileDialog.getExistingDirectory(
            self,
            "Google Drive의 SASEOK_GPU_QUEUE 폴더 선택",
            self.remote_queue_path_edit.text().strip() or str(self.project_dir),
        )
        if folder:
            self.remote_queue_path_edit.setText(folder)
            self.refresh_remote_queue(silent=True)

    def submit_colab_shot(self):
        shot = self._current_shot()
        if shot is None:
            return QMessageBox.information(self, "컷 선택", "Colab으로 보낼 컷을 먼저 선택하세요.")
        self.save_video_recipe()
        recipe = self.recipe_store.get(shot.scene_id)
        if recipe.inference.backend != "ltx-2b":
            return QMessageBox.information(
                self,
                "Colab GPU",
                "현재 Colab 워커의 실제 실행 백엔드는 LTX-Video 2B입니다. 추론 엔진을 ltx-2b로 선택하세요.",
            )
        try:
            queue = self._remote_queue()
            job = queue.submit_shot(
                self.project,
                shot,
                recipe,
                self.project_dir,
            )
        except Exception as exc:
            return QMessageBox.critical(self, "Colab 작업 등록 실패", str(exc))

        shot.generation_status = "queued"
        self.project.save(self.project_path)
        self.refresh_shot_combo()
        self.refresh_remote_queue(silent=True)
        QMessageBox.information(
            self,
            "Colab GPU 큐 등록 완료",
            f"{shot.id}\n{job['job_id']}\n\nColab Worker 노트북이 실행 중이면 자동으로 가져갑니다.",
        )

    def submit_colab_scene(self):
        self.save_video_recipe()
        scene_id = self._current_scene_id()
        recipe = self.recipe_store.get(scene_id)
        if recipe.inference.backend != "ltx-2b":
            return QMessageBox.information(
                self,
                "Colab GPU",
                "현재 Colab 워커는 ltx-2b 장면만 일괄 등록합니다.",
            )
        try:
            queue = self._remote_queue()
            jobs = queue.submit_scene_priority(
                self.project,
                scene_id,
                recipe,
                self.project_dir,
            )
            for job in jobs:
                self.project.shot(job["shot_id"]).generation_status = "queued"
            self.project.save(self.project_path)
            self.refresh_shot_combo()
            self.refresh_remote_queue(silent=True)
            QMessageBox.information(
                self,
                "장면 Colab 등록",
                f"장면 {scene_id}에서 호출 예산 {recipe.call_budget} 기준 {len(jobs)}개 컷을 등록했습니다.",
            )
        except Exception as exc:
            QMessageBox.critical(self, "장면 등록 실패", str(exc))

    def submit_colab_project_budgeted(self):
        """Queue each scene's highest-value shots within that scene's AI call budget."""
        if not self.project.scenes:
            return QMessageBox.information(self, "전체 프로젝트 등록", "등록할 장면이 없습니다.")

        self.save_video_recipe()
        recipes = [(scene, self.recipe_store.get(scene.id)) for scene in self.project.scenes]
        unsupported = [
            f"{scene.id:02d}. {scene.title}: {recipe.inference.backend}"
            for scene, recipe in recipes
            if recipe.inference.backend != "ltx-2b"
        ]
        if unsupported:
            return QMessageBox.warning(
                self,
                "Colab 백엔드 확인",
                "현재 Colab 워커는 ltx-2b만 실행할 수 있습니다. "
                "아래 장면의 추론 엔진을 ltx-2b로 바꾼 뒤 다시 시도하세요.\n\n"
                + "\n".join(unsupported),
            )

        preview = []
        total = 0
        for scene, recipe in recipes:
            selected = choose_generation_shots(self.project, scene.id, recipe)
            count = len(selected)
            total += count
            preview.append(
                f"{scene.id:02d}. {scene.title}: 예산 {recipe.call_budget}회 → 등록 {count}컷"
            )
        preview_text = "\n".join(preview)
        answer = QMessageBox.question(
            self,
            "전체 프로젝트 예산 자동 등록",
            "각 장면의 기존 AI 호출 예산과 우선순위를 그대로 적용합니다.\n"
            "전체 쇼트를 무조건 생성하지 않으며, 장면별 예산만큼 우선 컷을 Colab 큐에 등록합니다.\n\n"
            f"{preview_text}\n\n총 {total}개 컷을 등록할까요?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return

        try:
            queue = self._remote_queue()
            submitted = []
            for scene, recipe in recipes:
                jobs = queue.submit_scene_priority(
                    self.project,
                    scene.id,
                    recipe,
                    self.project_dir,
                )
                submitted.extend(jobs)
                for job in jobs:
                    self.project.shot(job["shot_id"]).generation_status = "queued"

            self.project.save(self.project_path)
            self.refresh_shot_combo()
            self.refresh_remote_queue(silent=True)
            QMessageBox.information(
                self,
                "전체 프로젝트 등록 완료",
                f"장면별 예산에 따라 {len(submitted)}개 컷을 Colab 큐에 등록했습니다.\n"
                "이미 대기/실행 중인 컷은 중복 등록하지 않았습니다. "
                "완료된 결과는 기존 타임라인 동기화 기능으로 반영됩니다.",
            )
        except Exception as exc:
            self.project.save(self.project_path)
            self.refresh_shot_combo()
            self.refresh_remote_queue(silent=True)
            QMessageBox.critical(
                self,
                "전체 프로젝트 등록 중 오류",
                f"{len(locals().get('submitted', []))}개 컷 등록 후 오류가 발생했습니다.\n{exc}",
            )

    def submit_bad_shots(self):
        self.save_video_recipe()
        scene_id = self._current_scene_id()
        recipe = self.recipe_store.get(scene_id)
        plan = regeneration_plan(self.project, scene_id, recipe)
        if not plan:
            return QMessageBox.information(
                self,
                "선택 재생성",
                "현재 품질 점수 기준으로 다시 생성할 컷이 없습니다.",
            )
        try:
            queue = self._remote_queue()
            jobs = []
            for item in plan:
                shot = self.project.shot(item.shot_id)
                latest = queue.latest_job_for_shot(shot.id)
                if latest and latest.get("status") in {"queued", "running"}:
                    continue
                jobs.append(queue.submit_shot(self.project, shot, recipe, self.project_dir))
                shot.generation_status = "queued"
            self.project.save(self.project_path)
            self.refresh_shot_combo()
            QMessageBox.information(
                self,
                "불량 컷 재생성",
                f"{len(jobs)}개 컷을 Colab 큐에 등록했습니다.\n"
                + "\n".join(f"{x.shot_id}: {x.reason}" for x in plan),
            )
        except Exception as exc:
            QMessageBox.critical(self, "재생성 등록 실패", str(exc))

    def show_colab_performance(self):
        try:
            queue = self._remote_queue()
            QMessageBox.information(
                self,
                "Colab GPU 성능 리포트",
                colab_performance_report(queue.list_jobs(["done", "failed"])),
            )
        except Exception as exc:
            QMessageBox.warning(self, "성능 리포트", str(exc))

    def refresh_remote_queue(self, silent: bool = True):
        try:
            queue = self._remote_queue()
            recovered = queue.recover_stale_running(timeout_seconds=300)
            synced = queue.sync_all_done(self.project, self.project_path)
            changed = bool(synced or recovered)
            for shot in self.project.shots:
                job = queue.latest_job_for_shot(shot.id)
                if not job:
                    continue
                mapping = {
                    "queued": "queued",
                    "running": "generating",
                    "done": "ready" if shot.visual else "generating",
                    "failed": "failed",
                    "cancelled": "pending",
                }
                next_state = mapping.get(job.get("status"), shot.generation_status)
                if next_state != shot.generation_status:
                    shot.generation_status = next_state
                    changed = True
            if changed:
                self.project.save(self.project_path)
                self.refresh_shot_combo()
            self.remote_status_label.setText(queue.worker_summary())
            if not silent:
                jobs = queue.list_jobs()
                active = sum(1 for x in jobs if x.get("status") in {"queued", "running"})
                done = sum(1 for x in jobs if x.get("status") == "done")
                failed = sum(1 for x in jobs if x.get("status") == "failed")
                QMessageBox.information(
                    self,
                    "Colab GPU 상태",
                    f"{queue.worker_summary()}\n대기/실행 {active} · 완료 {done} · 실패 {failed}\n"
                    f"자동 반영 {len(synced)}개 · 끊긴 작업 회수 {len(recovered)}개",
                )
        except Exception as exc:
            if hasattr(self, "remote_status_label"):
                self.remote_status_label.setText("Colab 큐 확인 실패")
            if not silent:
                QMessageBox.warning(self, "Colab GPU 상태", str(exc))

    def retry_remote_shot(self):
        shot = self._current_shot()
        if shot is None:
            return
        try:
            queue = self._remote_queue()
            job = queue.latest_job_for_shot(shot.id)
            if not job:
                raise ValueError("이 컷의 원격 작업이 없습니다.")
            queue.retry(job["job_id"])
            shot.generation_status = "queued"
            self.project.save(self.project_path)
            self.refresh_shot_combo()
        except Exception as exc:
            QMessageBox.warning(self, "재시도 실패", str(exc))

    def cancel_remote_shot(self):
        shot = self._current_shot()
        if shot is None:
            return
        try:
            queue = self._remote_queue()
            job = queue.latest_job_for_shot(shot.id)
            if not job:
                raise ValueError("이 컷의 원격 작업이 없습니다.")
            queue.cancel(job["job_id"])
            self.refresh_remote_queue(silent=True)
        except Exception as exc:
            QMessageBox.warning(self, "취소 실패", str(exc))

    def show_performance_plan(self):
        self.save_video_recipe()
        recipe = self.recipe_store.get(self._current_scene_id())
        text = performance_plan_text(self.project, self._current_scene_id(), recipe)
        QMessageBox.information(self, "연기 / 행동 타임라인", text or "계획이 없습니다.")

    def generate_selected_shot(self):
        shot = self._current_shot()
        if shot is None:
            return QMessageBox.information(self, "컷 선택", "생성할 컷을 먼저 선택하세요.")
        self.save_video_recipe()
        recipe = self.recipe_store.get(shot.scene_id)
        if recipe.inference.backend != "ltx-2b":
            return QMessageBox.information(
                self, "LTX 생성", "현재 직접 실행 연결은 LTX-Video 2B 백엔드에 연결되어 있습니다."
            )
        ok, detail = ltx_available()
        if not ok:
            return QMessageBox.information(
                self,
                "LTX 실행 준비 필요",
                detail + "\n\nLTX-Video를 설치한 뒤 LTX_VIDEO_HOME 환경변수를 저장소 경로로 설정하세요.",
            )
        try:
            job = build_job(self.project, shot, recipe, self.project_dir)
        except Exception as e:
            return QMessageBox.critical(self, "LTX 작업 생성 실패", str(e))

        shot.generation_status = "generating"
        self.project.save(self.project_path)
        self._active_ltx_job = job
        self._active_ltx_shot_id = shot.id

        self.ltx_process = QProcess(self)
        self.ltx_process.setWorkingDirectory(str(Path(detail)))
        self.ltx_process.finished.connect(self._on_ltx_finished)
        self.ltx_process.errorOccurred.connect(
            lambda _err: QMessageBox.critical(
                self, "LTX 실행 오류", self.ltx_process.errorString()
            )
        )
        self.generate_shot_button.setEnabled(False)
        self.generate_shot_button.setText("LTX 생성 중…")
        self.ltx_process.start(job.command[0], list(job.command[1:]))

    def _on_ltx_finished(self, exit_code, _exit_status):
        self.generate_shot_button.setEnabled(True)
        self.generate_shot_button.setText("선택 컷 LTX 생성")
        shot = self.project.shot(self._active_ltx_shot_id)
        if exit_code != 0:
            shot.generation_status = "failed"
            self.project.save(self.project_path)
            return QMessageBox.critical(
                self,
                "LTX 생성 실패",
                self.ltx_process.readAllStandardError().data().decode("utf-8", errors="replace")[-4000:],
            )
        try:
            out = finalize_job(self._active_ltx_job)
            shot.visual = str(out.relative_to(self.project_dir)).replace("\\", "/")
            shot.generation_status = "ready"
            shot.quality_score = None
            shot.quality_flags = []
            self.project.save(self.project_path)
            self.refresh_shot_combo()
            QMessageBox.information(self, "LTX 생성 완료", f"{shot.id}\n{out}")
        except Exception as e:
            shot.generation_status = "failed"
            self.project.save(self.project_path)
            QMessageBox.critical(self, "결과 처리 실패", str(e))

    def load_video_recipe(self):
        recipe = self.recipe_store.get(self._current_scene_id())
        idx = self.video_preset.findData(recipe.preset)
        if idx >= 0:
            self.video_preset.blockSignals(True)
            self.video_preset.setCurrentIndex(idx)
            self.video_preset.blockSignals(False)
        self.call_budget.setValue(recipe.call_budget)
        inf = recipe.inference
        self.video_backend.setCurrentText(inf.backend)
        self.video_width.setValue(inf.width)
        self.video_height.setValue(inf.height)
        self.video_duration.setValue(inf.duration_sec)
        self.video_steps.setValue(inf.steps)
        self.video_guidance.setValue(inf.guidance)
        self.video_seed.setValue(inf.seed)
        self.motion_strength.setValue(inf.motion_strength)
        self.character_lock.setValue(inf.character_lock)
        self.camera_prompt.setText(inf.camera_prompt)
        self.video_negative.setPlainText(inf.negative_prompt)
        self.post_upscale.setChecked(recipe.post.upscale)
        self.post_interpolation.setChecked(recipe.post.interpolation)

    def apply_video_preset(self):
        key = self.video_preset.currentData()
        if not key:
            return
        recipe = self.recipe_store.get(self._current_scene_id())
        apply_preset(recipe, str(key))
        self.load_video_recipe()

    def save_video_recipe(self):
        recipe = self.recipe_store.get(self._current_scene_id())
        recipe.preset = str(self.video_preset.currentData() or "high")
        recipe.call_budget = self.call_budget.value()
        inf = recipe.inference
        inf.backend = self.video_backend.currentText()
        inf.width = self.video_width.value()
        inf.height = self.video_height.value()
        inf.duration_sec = self.video_duration.value()
        inf.steps = self.video_steps.value()
        inf.guidance = self.video_guidance.value()
        inf.seed = self.video_seed.value()
        inf.motion_strength = self.motion_strength.value()
        inf.character_lock = self.character_lock.value()
        inf.camera_prompt = self.camera_prompt.text().strip()
        inf.negative_prompt = self.video_negative.toPlainText().strip()
        recipe.post.upscale = self.post_upscale.isChecked()
        recipe.post.interpolation = self.post_interpolation.isChecked()
        self.recipe_store.save()

    def show_generation_plan(self):
        self.save_video_recipe()
        plan = build_plan(self.project, self.project_dir, self.recipe_store)
        QMessageBox.information(self, "AI 영상 호출 계획", plan_text(plan))

    def export_video(self):
        out, _ = QFileDialog.getSaveFileName(
            self,
            "MP4 저장",
            str(self.project_dir / "SASEOK_STUDIO_PREVIEW.mp4"),
            "MP4 (*.mp4)",
        )
        if not out:
            return
        try:
            render(self.project, self.project_dir, Path(out))
        except Exception as e:
            return QMessageBox.critical(self, "렌더 실패", str(e))
        QMessageBox.information(self, "완료", f"렌더 완료\n{out}")


def main():
    app = QApplication(sys.argv)
    if len(sys.argv) > 1:
        project = Path(sys.argv[1]).resolve()
    else:
        project = Path(__file__).resolve().parents[1] / "saseok_studio_project.json"
        if not project.exists():
            from bootstrap import build
            build(Path(__file__).resolve().parents[1], project)
    window = StudioWindow(project)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
