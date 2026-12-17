# Performance, Lifecycle & Testing Reference

Verified against Flutter `3.44.0` / Dart `3.12.0` SDK APIs for `.agents/skills/eva-interactive-mascot/SKILL.md`.

---

## 1. Flutter Performance & Rendering Standards

### Repaint Isolation Without Widget Rebuilds

- Drive `MascotPainter` via `CustomPainter({Listenable? repaint})` using a `ChangeNotifier` (such as `MascotAnimationEngine`) or `AnimationController`.
- Keep `build()` static once mounted: animation ticks update pose parameters and call `notifyListeners()`, triggering only `paint()` without rebuilding parent widgets or `VoiceCallScreen`.
- Subscribe to `AiCallViewState` updates via granular Riverpod `ref.listen` / `ref.watch(...select(...))` so high-frequency `soundLevel` emissions do not rebuild unrelated call controls.
- Wrap the mascot `CustomPaint` in `RepaintBoundary` and verify layer isolation in DevTools (avoid redundant nested `RepaintBoundary` layers).

### Zero-Allocation Painting Loop

- Pre-allocate `Paint` objects and reusable `Path` instances inside component renderers or painter fields (call `path.reset()` per frame rather than instantiating new `Path()` / `Paint()` objects inside `paint()`).
- Cache `Shader` objects (`RadialGradient.createShader`, `LinearGradient.createShader`) keyed by `Size` and invalidate only when `Size` or theme colors change.
- Avoid heavy full-screen `BackdropFilter` or large-sigma `MaskFilter.blur` every frame; prefer soft radial gradients for ambient glow and 2.5D shading.

### Responsive Relative Coordinate System

- Normalize all mascot geometry to a reference square (`final unit = size.shortestSide;`) centered at `Offset(size.width / 2, size.height / 2)`.
- Apply hierarchical canvas transforms (`canvas.save()`, `translate`, `scale`, `rotate`, `restore`) from root body -> face plane (with subtle gaze parallax) -> eyes / brows / mouth so proportions hold across phones, tablets, and split-screen layouts.

### Lifecycle, Reduced Motion & Battery Discipline

- Manage `Ticker` / `AnimationController` with `SingleTickerProviderStateMixin` (or `TickerProviderStateMixin`) and always `dispose()` controllers, notifiers, and observers.
- Mix in `WidgetsBindingObserver` and override `didChangeAppLifecycleState(AppLifecycleState state)` to pause ticks on `inactive`, `paused`, `hidden`, or `detached`, and resume on `resumed`.
- Respect `TickerMode.of(context)` so off-screen routes stop ticking automatically.
- Respect `MediaQuery.disableAnimationsOf(context)`: when `true`, switch to a calm static or minimal-fade pose (zero continuous bobbing/blinking loops) while keeping all call semantics and controls intact.

### Profiling Protocol (No Unmeasured Claims)

- Never claim "60 FPS" or "optimal battery usage" from debug builds or code inspection alone.
- Run `flutter run --profile --dart-define=USE_MOCK_DATA=true` on a representative Android/iOS device (including a low-end or throttled target when available).
- Inspect Flutter DevTools Performance timeline:
  - Target UI + Raster frame times well within `16.67 ms` (60 Hz budget) during `aiSpeaking` with active audio envelopes and touch gestures.
  - Verify zero shader compilation jank spikes, low GC churn (Allocation / Memory view), and minimal widget rebuild counts (Track Widget Builds).
  - Compare against the existing `MorphingVoiceNodesVisualizer` baseline before concluding overhead.

---

## 2. Deterministic Testing & Quality Assurance Strategy

### Making Time & Randomness Deterministic

Follow the same deterministic tick pattern already used in `apps/eva_mobile/lib/features/coping/exercises/breathing/application/breathing_controller.dart`:

- Inject `math.Random` (`Random(42)` in tests, default `Random()` in runtime) into the blink and idle micro-motion schedulers.
- Expose a pure `step(Duration dt)` method on `MascotAnimationEngine` (separate from Flutter's `Ticker`) so unit and golden tests advance exact simulated time without wall-clock flakiness.

### Required Test Layers

1. **State Machine Unit Tests:**
   - Verify all 10 states (`idle`, `listening`, `thinking`, `speaking`, `happy`, `sad`, `concerned`, `surprised`, `sleeping`, `error`) and composite pairs (e.g., `speaking + concerned`).
   - Verify `isMuted == true` zeroes `userAudioLevel` during `listening` while preserving `aiAudioLevel` during `aiSpeaking`.
   - Verify `isCrisisSession == true` enforces calm/low-motion bounds.
2. **Interpolation & Parameter Unit Tests:**
   - Verify continuous retargeting under rapid state switches (`speaking -> interrupting -> listening`) with no visual snap or NaN propagation.
   - Verify audio sanitization for `0.0`, `1.0`, `-0.5`, `2.5`, `double.nan`, `double.infinity`.
   - Verify deterministic seeded blink timings and breathing periodicity across fixed `step(const Duration(milliseconds: 16))` calls.
3. **Widget & Interaction Tests:**
   - Tap/drag mascot widget: verify cosmetic touch response triggers without invoking call controller actions (mute, barge-in, end-call).
   - Verify `MediaQuery(data: MediaQueryData(disableAnimations: true), ...)` suppresses continuous motion.
   - Verify `WidgetsBindingObserver` pause/resume and widget unmount (`dispose`) leave zero active tickers or leaks.
   - Re-run existing `test/features/voice_call/` regression suite (`ai_call_controller_test.dart`, `ai_audio_playback_service_test.dart`, `voice_call_emergency_ui_test.dart`).
4. **Animation Transition Tests:**
   - Pump explicit frame intervals (`tester.pump(const Duration(milliseconds: 16))`) across state changes to assert monotonic convergence toward target pose without oscillation overflow.
5. **Golden Tests (Visual Regression):**
   - Render `MascotWidget` in a fixed-size `RepaintBoundary` with deterministic clock (`t = 0`, `t = 500ms`) and fixed seed for canonical poses (`idle_neutral`, `listening_attentive`, `thinking_gaze`, `speaking_open_mouth`, `concerned_calm`, `happy_smile`, `sleeping`, `error`).
   - Assert with `expectLater(find.byType(MascotWidget), matchesGoldenFile('goldens/<pose>.png'))`.
6. **Live Visual QA (Mock Mode + Marionette):**
   - Run `flutter run -t lib/main_marionette.dart --dart-define=USE_MOCK_DATA=true` on Android emulator/device (never against production backend).
   - Use `marionette` MCP (`connect` with `required_ui_libraries: []`, `get_interactive_elements`, `take_screenshots`, `tap`, `get_logs`, `hot_reload`) to inspect visual alignment, layout clearance, and touch feedback. Remember screenshots verify layout/appearance, not 60 FPS motion smoothness.
