---
name: eva-interactive-mascot
description: Design, implement, optimize, and visually verify the interactive 2D EVA mascot in the consumer Flutter voice call screen using pure Flutter CustomPainter, Canvas, AnimationController, and procedural Dart state machines while preserving call lifecycle, safety UI, and app architecture.
---

# EVA Interactive 2D Mascot Skill (Native Flutter CustomPainter)

Use this skill whenever designing, implementing, refactoring, profiling, or visually verifying the interactive 2D mascot, procedural character animations, facial expressions, or voice-reactive avatar visuals in `apps/eva_mobile`.

## 1. Technology Mandate & Core Principles

Build the mascot strictly with native Flutter SDK and Dart APIs:

- `CustomPainter`, `Canvas`, `Path`, `Paint`, gradients, and geometric transforms
- `AnimationController`, `TickerProvider`, `Tween`, `TweenSequence`, `CurvedAnimation`
- `Listenable` repaint notifications (`CustomPainter(repaint: ...)`)
- Pure Dart state machine, interpolation math, and procedural parameter-driven rendering

**Prohibited:** Do not introduce external animation engines, external visual animation editors, exported binary animation formats, native animation runtime binaries, or unnecessary third-party packages.

Core qualities this approach guarantees:

- Code-first and fully editable by coding agents with Flutter hot reload
- Zero watermarks, zero licensing fees, zero external export pipelines
- Cross-platform Android and iOS parity using Flutter's built-in renderer
- Deterministic unit, widget, and golden testability

## 2. Scope & Repository Architecture Boundaries

- **Target app:** `apps/eva_mobile` only (do not touch `apps/eva_counselor_mobile`, `apps/backend`, `packages/ai`, or counselor WebRTC).
- **Single source of truth:** `AiCallController` and `AiCallViewState` (Riverpod) own conversation state, audio streams, billing, and crisis escalation. Never modify domain or controller logic to drive visuals.
- **Cohesion & modularity:** Follow `apps/eva_mobile/AGENTS.md` and `.agents/rules/cohesion-and-modularity.md`. Keep `VoiceCallScreen` as a layout coordinator and place mascot rendering, controllers, and painters in dedicated files under `presentation/widgets/mascot/`.
- **Existing key files:**
  - `apps/eva_mobile/lib/features/voice_call/domain/entities/call_state.dart`
  - `apps/eva_mobile/lib/features/voice_call/presentation/controllers/ai_call_state.dart`
  - `apps/eva_mobile/lib/features/voice_call/presentation/controllers/ai_call_controller.dart`
  - `apps/eva_mobile/lib/features/voice_call/presentation/screens/voice_call_screen.dart` (`_buildInteractiveAvatarOrb`)
  - `apps/eva_mobile/lib/features/voice_call/presentation/widgets/morphing_voice_nodes_visualizer.dart` (keep as fallback)
  - `apps/eva_mobile/lib/features/voice_call/data/services/ai_audio_playback_service.dart`

## 3. Recommended Modular Mascot Architecture

Place mascot code under `apps/eva_mobile/lib/features/voice_call/presentation/widgets/mascot/` using this separation of concerns:

```text
mascot/
├── mascot_widget.dart              # StatefulWidget, TickerProvider, GestureDetector, RepaintBoundary, lifecycle
├── mascot_painter.dart             # CustomPainter(repaint: Listenable), coordinate setup, component dispatch
├── mascot_controller.dart          # Bridges AiCallViewState / AI events into activity, expression, and impulse targets
├── mascot_state.dart               # MascotActivityState, MascotExpressionState, and composite MascotState
├── mascot_config.dart              # Named proportions, palette tokens, timing curves, and motion constants
├── mascot_animation_engine.dart    # Fixed/variable dt stepper, damping, procedural channels, blending
├── models/
│   ├── mascot_pose.dart            # Final frame-ready geometric pose consumed by CustomPainter
│   ├── mascot_expression.dart      # Expression presets mapping emotion/intent to target facial parameters
│   └── mascot_parameters.dart      # Normalized continuous channels (eye, gaze, mouth, body, touch)
├── components/
│   ├── body.dart                   # Base silhouette, soft gradient shading, rim highlight, ambient halo
│   ├── eyes.dart                   # Sclera/pupil/iris, blink lid scaling, specular highlight, gaze offset
│   ├── eyebrows.dart               # Optional expressive brows (create only if character design includes them)
│   ├── mouth.dart                  # Neutral, smile, concern, amplitude/RMS aperture, optional viseme shapes
│   ├── limbs.dart                  # Optional limbs/floating hands (omit if minimalist floating head/orb)
│   └── accessories.dart            # Optional EVA brand accents (omit if unused)
└── animations/
    ├── idle_animation.dart         # Breathing, gentle float, non-monotonous blinking
    ├── listening_animation.dart    # Attentive posture, subtle mic RMS halo/lean
    ├── thinking_animation.dart     # Calm gaze shift, subtle head tilt/bob
    ├── speaking_animation.dart     # Amplitude/RMS (or viseme) mouth kinematics, speech bounce
    ├── expression_animation.dart   # Expression target resolver and micro-motion modifiers
    └── transition_animation.dart   # Interruption-safe retargeting and spring/damping interpolation
```

**Sweet-spot discipline:** Avoid god classes and hardcoded magic numbers, and avoid overengineering. Omit optional component files (`eyebrows.dart`, `limbs.dart`, `accessories.dart`) if the approved EVA visual design does not draw those parts.

## 4. Visual Design & Agent Workflow

Follow this 11-step iterative loop when creating or refining the mascot:

1. **Analyze visual references:** Inspect EVA brand colors (`apps/eva_mobile/lib/theme/app_colors.dart`), typography, and any user-provided reference images. Use images strictly as design reference, never as mandatory runtime animation assets.
2. **Define silhouette, proportions, and identity:** Establish normalized radii, aspect ratios, lighting direction, and contrast in `mascot_config.dart` while staying original to EVA.
3. **Decompose into geometric primitives:** Break the character into layered shapes (`RRect`, `Oval`, cubic Bezier `Path`, soft radial/linear gradients, subtle shadows).
4. **Define coordinate system and transform hierarchy:** Normalize drawing to a centered unit canvas scaled from `Size` so root transforms (float, squash/stretch, tilt) propagate cleanly to child features (face, eyes, mouth).
5. **Build static procedural rendering:** Implement `mascot_painter.dart` and `components/` with zero per-frame allocations and verify static poses via hot reload or golden screenshots.
6. **Define animation parameters:** Model continuous normalized channels in `models/mascot_parameters.dart` and `models/mascot_pose.dart`.
7. **Implement activity and expression states:** Wire dual-axis state resolution in `mascot_state.dart`, `mascot_controller.dart`, and `animations/`.
8. **Implement procedural blending and interruption:** Add `dt`-based smoothing, spring rebound, blinking, breathing, gaze, mouth envelope tracking, and cosmetic touch reactions in `mascot_animation_engine.dart`.
9. **Run visual and interaction testing:** Test in mock mode via `flutter-workflow` and Marionette (`flutter run -t lib/main_marionette.dart --dart-define=USE_MOCK_DATA=true`), inspecting screenshots and widget/golden tests.
10. **Run performance profiling:** Profile in `--profile` mode using Flutter DevTools on a representative device before claiming 60 FPS readiness.
11. **Iterate from evidence:** Adjust timing curves, proportions, or repaint scope based on screenshots, test failures, and DevTools frame timings.

## 5. Safety, Conversation, and Accessibility Rules

- **Preserve existing call UX:** Never alter `AiCallController` turn flow, hybrid auto / push-to-talk semantics, billing sheet, exit dialog, or post-call navigation.
- **Fix `isMuted` vs `aiSpeaking` separation:** Audit `voice_call_screen.dart` where `soundLevel` is zeroed on `isMuted`. In the mascot adapter, `isMuted` must disable mic reactivity (`userAudioLevel = 0.0`) only and must not suppress AI playback mouth movement (`aiAudioLevel`) while `CallState.aiSpeaking` is active.
- **Crisis safety (`isCrisisSession`):** Force calm, low-motion mode. Never obscure `InCallEmergencyCard`, imply a clinical diagnosis, or mirror user distress aggressively.
- **User emotion metadata (`detectedEmotion`):** Represents the user, not EVA. Do not map user sadness or anger directly onto a sad or angry mascot face; apply conservative empathetic mapping (`concerned` / warm attentive) with confidence gating only when explicitly designed.
- **Cosmetic-only touch:** Taps or drags on the mascot may trigger local visual reactions (look-at, soft squash/rebound) only. Touch must never toggle mute, trigger barge-in, start recording, or end a call.
- **Accessibility & lifecycle:** Respect `MediaQuery.disableAnimationsOf(context)` (static/minimal-motion fallback), `TickerMode.of(context)`, and `WidgetsBindingObserver` app background pausing. Keep `MorphingVoiceNodesVisualizer` as a fallback option.

## 6. Supporting Technical References (Progressive Disclosure)

Load these focused references when implementing the corresponding subsystem:

- **Dual-axis state machine, procedural animation formulas, and AI conversation integration:** read `references/state-machine-and-animation.md`
- **Flutter CustomPainter performance standards, DevTools profiling, deterministic testing, and QA workflow:** read `references/performance-and-testing.md`

## 7. Validation & Delivery Checklist

Before marking mascot work complete, verify all applicable items:

- [ ] Pure Flutter SDK implementation (`CustomPainter` + `AnimationController` + `Listenable`); no external animation engines added
- [ ] `AiCallController`, domain entities, backend, and production `lib/main.dart` untouched unless explicitly scoped
- [ ] Dual-axis activity + expression composition works with smooth, interruption-safe transitions
- [ ] Audio inputs clamped to `0.0..1.0` with `NaN`/infinity guards; mouth returns to neutral at zero level
- [ ] Deterministic virtual clock and seeded RNG injected for unit, transition, and golden tests
- [ ] `MediaQuery.disableAnimationsOf(context)`, `TickerMode`, background pause, and controller `dispose()` verified
- [ ] `flutter analyze` passes with zero issues and `flutter test test/features/voice_call/` plus new mascot unit/widget/golden tests pass
- [ ] Visual review completed in mock mode (hot reload / Marionette screenshots) and performance claims backed by Flutter DevTools profile measurements
