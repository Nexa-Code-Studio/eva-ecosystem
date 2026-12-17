# EVA Mascot Tooling Setup & Readiness Report

> **Date:** 2026-12-10 (Finalized after switching to native Flutter CustomPainter + AnimationController)
> **Branch:** `feat/214-interactive-2d-mascot-voice-call` (HEAD `b53179b96b4b9226dc117974831af4145c357df1`, based on `origin/main`)
> **Architecture Decision:** Pure Native Flutter (`CustomPainter` + `Canvas` + `AnimationController` + `Listenable` + Dart State Machine). External animation engines (including Rive) are removed from the repository and rejected for production.
> **Overall Readiness Status:** `READY` for Phase 2 implementation.

---

## 1. Final Technology Decision & Rationale

After completing the Phase 1 tooling evaluation and proof of concept, the project decided to **drop Rive completely** and build the EVA interactive 2D mascot exclusively on **Flutter SDK (`CustomPainter` + `AnimationController`)**:

- **Commercial / Branding Finding:** Exporting `.riv` assets from a Free workspace injected a mandatory splash-screen watermark into the output file. Avoiding external licensing costs and watermarks is a hard requirement.
- **Zero Native Engine Overhead:** Removing `rive` eliminated `rive_native` native binary downloads, cross-platform plugin registrants, and an extra Kotlin Gradle Plugin warning on Android.
- **Code-First & AI-Agent Friendly:** Procedural vector rendering in Dart supports instant Flutter hot reload, deterministic unit/golden testing, zero external authoring editors, and aligns with EVA's existing `CustomPainter` + deterministic `Ticker` pattern already used in `apps/eva_mobile/lib/features/coping/exercises/breathing/` and `MorphingVoiceNodesVisualizer`.
- **No Replacement Engine:** No alternative external animation engine (Lottie, Flame, Flutter Scene, etc.) is added.

---

## 2. Audit Snapshot & Environment

- **OS & Architecture:** Nobara Linux 44 (KDE Plasma Desktop Edition), kernel `7.2.11-200.nobara.fc44.x86_64`, `x86_64`
- **Flutter / Dart:** Flutter `3.44.0` (stable), Dart `3.12.0` (stable), DevTools `2.57.0`
- **Node / npm:** Node `v24.15.0`, npm `11.12.1`
- **Antigravity CLI:** `agy 1.5.27`
- **Devices & Toolchains (`flutter doctor -v`):**
  - Android SDK `36.0.0`, emulator `Pixel_6_API_35` (`emulator-5554`, API 35) verified running with Marionette MCP
  - Linux desktop toolchain (`clang 22.1.8`, `cmake 4.3.0`, `ninja 1.13.2`, OpenGL 4.6); note `eva_mobile` Linux desktop run requires `gstreamer-1.0` (`audioplayers_linux`)
  - Chrome web executable not installed (`[✗] Chrome - develop for the web`)
- **Verified Codebase & Regression Baseline (`apps/eva_mobile` after removing Rive):**
  - `flutter analyze`: `No issues found! (ran in 5.0s)`
  - `flutter test test/features/voice_call/`: `All 20 tests passed!`
  - `test/screens/main_shell_and_call_screen_test.dart`: pre-existing offline hang in `renders AI ripple wave rings when in aiSpeaking state` due to live WebSocket attempt (`wss://eva.nexacode.dev/api/v1/call/ws/...`); documented as pre-existing baseline issue.
  - Audited `apps/eva_mobile/lib/features/voice_call/presentation/screens/voice_call_screen.dart#L1316`: currently computes `final double soundLevel = state.isMuted ? 0.0 : state.soundLevel;`, which zeroes `soundLevel` during `CallState.aiSpeaking` when muted. Phase 2 mascot controller must separate `userAudioLevel` (gated by `!isMuted && listening`) from `aiAudioLevel` (active during `aiSpeaking` regardless of mic mute).

---

## 3. Tooling & Dependencies: Retained vs Removed

### Retained & Verified Active Stack

| Priority | Component | Source / Version | Scope / Path | Status | Verification Evidence |
|---|---|---|---|---|---|
| P0 | Flutter SDK (`CustomPainter`, `Canvas`, `AnimationController`, `TweenSequence`, `Listenable`, `MediaQuery.disableAnimationsOf`, `matchesGoldenFile`) | Flutter `3.44.0` / Dart `3.12.0` | `apps/eva_mobile` | `VERIFIED` | Signatures verified directly against local Flutter 3.44.0 SDK source. |
| P0 | Official Flutter Antigravity plugin | `flutter@antigravity-plugins-official` (`1.0.7`) | User Antigravity plugins | `INSTALLED` & `VERIFIED` | 25 skills, `flutter_a11y_agent`, 2 rules, Dart MCP (`analyze_files` returned `No errors`). |
| P0 | Promoted EVA Mascot Skill | `.agents/skills/eva-interactive-mascot/` | Workspace VCS | `PROMOTED` & `VERIFIED` | Refactored to pure Flutter `CustomPainter` + progressive disclosure (`SKILL.md` + 2 `references/` files). |
| P0 | Existing Workspace Skills | `.agents/skills/flutter-workflow/` (+ 8 existing repo skills) | Workspace VCS | `RETAINED` | Used for mock/local runs, `flutter analyze`, and `flutter test`. |
| P1 | Marionette MCP + `marionette_flutter` | `marionette_mcp 1.0.0` + `marionette_flutter ^1.0.0` | `~/.gemini/config/mcp_config.json` + `apps/eva_mobile/pubspec.yaml` + `apps/eva_mobile/lib/main_marionette.dart` | `INSTALLED` & `VERIFIED` | Live Android emulator (`emulator-5554`) smoke test passed (`connect`, `get_interactive_elements`, `take_screenshots`, `tap`, `get_logs`, `disconnect`). Production `lib/main.dart` untouched. |
| P1 | Marionette Antigravity Skills | `leancodepl/marionette_mcp` | `~/.gemini/config/skills/marionette-flutter-*` | `INSTALLED` & `VERIFIED` | `marionette-flutter-setup`, `marionette-flutter-drive-app`, `marionette-flutter-to-patrol`. |

### Removed / Unused Rive Artifacts

| Component | Action Taken | Status | Notes / Optional Cleanup |
|---|---|---|---|
| `rive: ^0.14.11` & `rive_native: 0.1.11` (`graphs: 2.3.2`) | Removed via `flutter pub remove rive` | `REMOVED` | Zero Rive packages in `pubspec.yaml` or `pubspec.lock`; desktop plugin registrants reverted cleanly. |
| Global Antigravity `rive` skill | Removed via `npx skills remove -g rive -a antigravity -y` | `REMOVED` | No longer loaded in Antigravity skill discovery. |
| Rive Editor MCP / Community Rive skills | Never installed | `NOT_NEEDED` | Excluded by final architecture decision. |
| Machine-local Rive CLI (`~/.rive/bin/rive`) | Left untouched (user-installed) | `UNUSED_BY_EVA` | Optional manual removal if not needed for other projects: `rm -rf ~/.rive`. |

---

## 4. Recommended Modular Mascot Architecture (Phase 2)

Target location: `apps/eva_mobile/lib/features/voice_call/presentation/widgets/mascot/` (aligning with `apps/eva_mobile/AGENTS.md` and `.agents/rules/cohesion-and-modularity.md`):

- `mascot_widget.dart`: `StatefulWidget` owning `TickerProvider`, `WidgetsBindingObserver`, `MediaQuery.disableAnimationsOf`, `GestureDetector` (cosmetic touch), `RepaintBoundary`, and `MorphingVoiceNodesVisualizer` fallback.
- `mascot_painter.dart`: `CustomPainter(repaint: Listenable)` managing normalized relative coordinates and component paint dispatch with cached `Paint`/`Path`/`Shader`.
- `mascot_controller.dart`: presentation adapter mapping `AiCallViewState` and future AI metadata (STT/LLM/TTS/RMS/viseme/emotion) into dual-axis targets.
- `mascot_state.dart`: `MascotActivityState` (`idle`, `listening`, `thinking`, `speaking`, `sleeping`, `error`) + `MascotExpressionState` (`neutral`, `happy`, `sad`, `concerned`, `surprised`).
- `mascot_config.dart`: centralized proportions, palette tokens (`AppColors`), and motion timing constants.
- `mascot_animation_engine.dart`: `ChangeNotifier` with deterministic `step(Duration dt)` + seeded `Random` driving `dt`-independent damping, breathing, blinking, gaze, squash/stretch, mouth envelope, and secondary motion.
- `models/`: `mascot_pose.dart`, `mascot_expression.dart`, `mascot_parameters.dart`.
- `components/`: `body.dart`, `eyes.dart`, `mouth.dart` (plus `eyebrows.dart`, `limbs.dart`, `accessories.dart` only if required by approved visual design).
- `animations/`: `idle_animation.dart`, `listening_animation.dart`, `thinking_animation.dart`, `speaking_animation.dart`, `expression_animation.dart`, `transition_animation.dart`.

---

## 5. Trade-offs, Risks & Mitigations (`CustomPainter`)

| Risk / Limitation | Impact | Mitigation |
|---|---|---|
| Complex organic/skeletal artwork is harder to author in code than in a timeline GUI | Slower iteration if character design becomes overly illustrative | Keep EVA's mascot clean, geometric, rounded 2.5D (soft gradients, layered ovals/RRects/Beziers, parallax depth) matching EVA's minimalist visual identity. |
| Per-frame allocations (`Paint`, `Path`, `Shader`) or heavy `MaskFilter.blur` can cause GC churn or raster jank on low-end devices | Frame drops below 60 FPS or audio glitching | Pre-allocate `Paint`/`Path` (`path.reset()`), cache `Shader` per `Size`, use soft radial gradients instead of heavy per-frame blurs, isolate with `CustomPainter(repaint: Listenable)` + `RepaintBoundary`, and verify in `--profile` mode via DevTools. |
| Hand-coded easing can feel mechanical if not carefully tuned | Unnatural or robotic character motion | Use asymmetric breathing curves, seeded non-monotonous blink intervals, area-preserving squash/stretch, secondary motion lag, and `dt`-based exponential damping. |
| Visual regressions across refactors | Subtle proportion/alignment drift | Inject deterministic clock + seeded RNG and add `matchesGoldenFile` golden tests + Marionette screenshot checks in mock mode. |

---

## 6. Phase 2 Implementation Roadmap

1. **Visual Specification & Static Render:** Define EVA mascot geometry, colors (`AppColors`), and normalized coordinates in `mascot_config.dart` + `components/` + `mascot_painter.dart`; verify canonical static poses via hot reload and golden tests.
2. **State Machine & Procedural Engine:** Implement `mascot_state.dart`, `models/`, `animations/`, and `mascot_animation_engine.dart` with deterministic `step(Duration dt)` and seeded `Random`; add unit tests covering all 10 states, combinations (`speaking + concerned`), rapid interruptions, and audio clamping/`NaN` guards.
3. **Presentation Adapter & Voice Call Integration:** Implement `mascot_controller.dart` and `mascot_widget.dart` (fixing `isMuted` vs `aiSpeaking` gating, `isCrisisSession` calm mode, `MediaQuery.disableAnimationsOf`, `WidgetsBindingObserver`, cosmetic touch, and `MorphingVoiceNodesVisualizer` fallback); wire into `_buildInteractiveAvatarOrb` in `voice_call_screen.dart`.
4. **Testing, Visual QA & Profiling:** Run `flutter analyze`, full `test/features/voice_call/` + new mascot unit/widget/golden tests, Marionette mock visual walkthrough on Android emulator (`lib/main_marionette.dart`), and Flutter DevTools `--profile` benchmark targeting 60 FPS (`<= 16.67 ms` frame time).

---

## 7. Readiness Checklist

- [x] Rive dependency (`rive`, `rive_native`) removed from `apps/eva_mobile` and global `rive` skill removed from Antigravity
- [x] Official Flutter plugin (`1.0.7`), Dart MCP, and `flutter-workflow` verified active
- [x] Marionette (`marionette_mcp 1.0.0`, `marionette_flutter ^1.0.0`, `lib/main_marionette.dart`, 3 skills) verified live on Android emulator
- [x] Refactored `eva-interactive-mascot` skill promoted to `.agents/skills/eva-interactive-mascot/` with progressive disclosure and zero Rive instructions
- [x] `apps/eva_mobile` passes `flutter analyze` (`No issues found!`) and `flutter test test/features/voice_call/` (20/20 tests)
- [x] Production `lib/main.dart`, `VoiceCallScreen`, `_buildInteractiveAvatarOrb`, and `MorphingVoiceNodesVisualizer` preserved untouched
