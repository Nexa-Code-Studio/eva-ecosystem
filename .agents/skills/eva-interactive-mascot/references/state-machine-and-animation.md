# State Machine, Procedural Animation & AI Integration Reference

Detailed engineering specification for `.agents/skills/eva-interactive-mascot/SKILL.md`.

---

## 1. Dual-Axis Interactive State Machine

Separate **what the mascot is doing** (`MascotActivityState`) from **how the mascot feels/responds emotionally** (`MascotExpressionState`) so both combine cleanly (for example: `speaking` + `concerned`, `listening` + `happy`, `thinking` + `neutral`).

### Required State Coverage

| Axis | States | Behavioral Intent |
|---|---|---|
| `MascotActivityState` | `idle`, `listening`, `thinking`, `speaking`, `sleeping`, `error` | Controls posture, breathing cadence, gaze pattern, audio channel reactivity, and mouth drive |
| `MascotExpressionState` | `neutral`, `happy`, `sad`, `concerned`, `surprised` | Modifies eye aperture/shape, brow angle/height, mouth curvature, cheek/halo warmth |
| Safety / Override Flags | `calmMode`, `reducedMotion`, `isMuted`, `isUserSpeaking` | Dampens amplitude/speed in crisis or reduced-motion modes; gates mic vs playback channels |

### Continuous Animation Parameters (`MascotParameters` / `MascotPose`)

Drive rendering strictly from normalized numeric parameters rather than branching draw code on raw enums:

- **Body & root transform:** `bodyOffsetY` (relative fraction of height), `bodyTiltRad`, `scaleX`, `scaleY`, `haloIntensity` (`0..1`), `haloColorBlend` (`0..1`)
- **Eyes & brows:** `leftEyeOpenness` (`0..1`), `rightEyeOpenness` (`0..1`), `gazeX` (`-1..1`), `gazeY` (`-1..1`), `browLift` (`-1..1`), `browTilt` (`-1..1`)
- **Mouth:** `mouthOpenness` (`0..1`), `mouthWidth` (`0.5..1.3`), `mouthCurve` (`-1..1`, frown to warm smile), `visemeWeights` (optional map/vector when viseme metadata is provided)
- **Touch & secondary impulse:** `touchSquash` (`0..1`), `touchLookX` (`-1..1`), `touchLookY` (`-1..1`), `secondaryLagY`, `secondaryLagTilt`

### Smooth Interruption-Safe Transitions

Never hard-snap or queue stale animations when states change mid-transition (such as `speaking -> interrupting -> listening`):

1. **Continuous retargeting:** Compute target `MascotParameters` from the current `(activity, expression, audio, flags)` tuple, then move current parameters toward target using frame-rate-independent damping:
   ```dart
   double damp(double current, double target, double lambda, double dt) {
     final clampedDt = dt.clamp(0.0, 0.05);
     return lerpDouble(current, target, 1.0 - math.exp(-lambda * clampedDt))!;
   }
   ```
2. **Per-channel responsiveness (initial tuning hypotheses, validate on device):**
   - Pose/expression transitions: `180-350 ms` (`lambda` ~ `8-14`)
   - Interrupt release (`speaking -> listening`): `80-150 ms` (`lambda` ~ `20-30`)
   - Audio mouth attack: `30-80 ms` (`lambda` ~ `35-55`); release: `100-180 ms` (`lambda` ~ `14-22`)
   - Touch rebound: critically or slightly under-damped spring settling in `250-450 ms`

---

## 2. Procedural Animation System

Compose independent procedural channels additively (or with explicit priority ownership) so layers never fight over the same property:

| Channel | Procedural Technique | Key Character Principle |
|---|---|---|
| **Natural breathing** | Asymmetric sine wave (slightly faster inhale, slower exhale) over `3.2-4.8 s` modulating `bodyOffsetY` and subtle `scaleX`/`scaleY` | Organic rhythm, avoids robotic linear ping-pong |
| **Non-monotonous blinking** | Seeded RNG interval scheduler (`2.2-6.0 s`), occasional double-blink (~12% probability), fast close (`~60 ms`), softer open (`~110 ms`) | Prevents mechanical metronome blinking; pause/slow during `sleeping` |
| **Eye tracking & gaze** | Smooth saccade targets (`gazeX`, `gazeY`) with micro-fixation holds; shifts slightly upward/sideways in `thinking`; centers on user in `listening`; tracks touch pointer briefly | Gives perceived attentiveness and depth (2.5D parallax between face contour and eyes) |
| **Body bobbing** | Low-amplitude harmonic vertical drift coupled with slight rotational tilt (`+/- 0.03 rad`) | Reinforces buoyant floating feel |
| **Squash & stretch** | Area-preserving coupling: when `scaleY = 1 + s`, set `scaleX = 1 / (1 + s)` (clamped to subtle bounds, e.g., `0.92..1.08`) | Adds tactile softness on touch, surprise, and speech emphasis |
| **Anticipation & follow-through** | Brief pre-dip (`40-70 ms`) before larger gesture or touch pop; secondary spring lag on halo, cheeks, or accessories | Eliminates rigid start/stop motion |
| **Facial expression transitions** | Blend expression preset tables (`MascotExpression`) smoothly into eye aperture, brow tilt, and mouth curve | Allows seamless `neutral -> concerned` or `happy` blends |
| **Mouth movement** | Envelope follower with asymmetric attack/release on clamped `aiAudioLevel` (`0..1`), returning strictly to closed/neutral at `0.0`; optional viseme shape blend when TTS viseme timestamps exist | Amplitude-driven speech realism without fake timers |
| **Secondary motion** | Spring-damped follower reading root velocity (`bodyOffsetY`, `bodyTiltRad`) to drive subtle parallax on facial features and soft outer halo | Creates 2.5D depth illusion on pure 2D Canvas |
| **Gesture & touch interaction** | Local tap/drag handler injects transient `touchSquash` impulse and temporary `touchLookX/Y` attraction that decays cleanly back to active state | Responsive and playful while remaining strictly cosmetic |

---

## 3. AI Conversation Integration Architecture

Keep mascot rendering strictly decoupled from STT, LLM, TTS, WebSocket, and audio capture internals. Never call AI APIs inside frame ticks; consume high-level conversation events and audio envelopes locally.

```text
AI Conversation Events (STT / LLM / TTS / Playback RMS / Optional Visemes / Emotion Metadata)
        |
        v
MascotStateController (Presentation Adapter)
        |
        v
Expression & Activity Resolver (Safety & Confidence Gating)
        |
        v
MascotAnimationEngine (Local dt Procedural & Damping Loop)
        |
        v
Interpolated MascotPose / MascotParameters (ChangeNotifier / Listenable)
        |
        v
MascotPainter (CustomPainter / Canvas)
```

### Mapping Existing EVA `AiCallViewState`

| `AiCallViewState` Signal | Resolved Mascot Input | Guardrails |
|---|---|---|
| `CallState.idle` | `activity = idle`, `userAudio = 0`, `aiAudio = 0` | Calm breathing & blinking |
| `CallState.listening` (`isUserSpeaking == false`) | `activity = listening`, neutral mouth | Attentive centered gaze |
| `CallState.listening` (`isUserSpeaking == true`) | `activity = listening`, `userAudio = isMuted ? 0 : clamp(soundLevel)` | Subtle halo/attentive lean; mouth remains closed |
| `CallState.thinking` | `activity = thinking`, `userAudio = 0`, `aiAudio = 0` | Calm upward/side gaze shift; not frantic |
| `CallState.aiSpeaking` | `activity = speaking`, `aiAudio = clamp(soundLevel)` | Do **not** zero `aiAudio` when `isMuted == true`; neutral mouth if envelope is `0` |
| `CallState.interrupting` | Fast blend toward `listening`, `aiAudio = 0` | Release speaking pose in `80-150 ms` |
| `CallState.ended` / `isFinalizing` / `isBillingEnded` | `activity = idle` or gentle settle (`sleeping` if idle timeout) | Never block navigation or disposal |
| `CallState.error` | `activity = error`, `expression = concerned` | Calm pose; keep existing retry UI clear |
| `isCrisisSession == true` | `calmMode = true`, `expression = concerned` (low-motion) | Dampen motion; never cover `InCallEmergencyCard` |
| `detectedEmotion` + `detectedEmotionConfidence` | Optional empathetic expression hint (`calm/concerned/warm`) | Never mirror user distress into sad/angry EVA; require confidence threshold; default `neutral` for MVP |

### Audio Input Sanitization

Always sanitize incoming numeric signals before entering the animation engine:

```dart
double sanitizeAudioLevel(double value) {
  if (!value.isFinite) return 0.0;
  return value.clamp(0.0, 1.0);
}
```

Reset `userAudioLevel` and `aiAudioLevel` immediately on state transitions to avoid stale envelope bleed across turns.
