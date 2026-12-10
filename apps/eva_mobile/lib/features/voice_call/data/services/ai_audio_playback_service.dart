import 'dart:async';
import 'dart:collection';
import 'dart:math' as math;
import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';

import '../../config/call_config.dart';

class QueuedAudioChunk {
  final Uint8List bytes;
  final int assistantTurnId;
  final int sequence;
  final List<double> envelope;

  const QueuedAudioChunk({
    required this.bytes,
    required this.assistantTurnId,
    required this.sequence,
    this.envelope = const [],
  });
}

/// Service managing sequential audio chunk queueing, playback, and instant cancellation.
class AiAudioPlaybackService {
  final AudioPlayer _player;

  AiAudioPlaybackService({AudioPlayer? player}) : _player = player ?? AudioPlayer() {
    _initPlayerListeners();
  }

  final Queue<QueuedAudioChunk> _queue = Queue<QueuedAudioChunk>();
  final Set<int> _cancelledTurnIds = <int>{};

  int _currentAssistantTurnId = 0;
  int _stopEpoch = 0;
  bool _isPlaying = false;
  bool _isAdvancingChunk = false;
  bool _isStreamFinished = false;
  DateTime? _lastChunkCompletedAt;

  final StreamController<int> _playbackCompletedController =
      StreamController<int>.broadcast();
  final StreamController<double> _soundLevelController =
      StreamController<double>.broadcast();

  Stream<int> get onPlaybackCompleted => _playbackCompletedController.stream;
  Stream<double> get soundLevelStream => _soundLevelController.stream;
  bool get isPlaying => _isPlaying;
  int get currentAssistantTurnId => _currentAssistantTurnId;
  bool isTurnCancelled(int assistantTurnId) => _cancelledTurnIds.contains(assistantTurnId);

  Timer? _envelopeTimer;
  final Stopwatch _playbackStopwatch = Stopwatch();

  void _initPlayerListeners() {
    _player.onPlayerComplete.listen((_) async {
      final epoch = _stopEpoch;
      _stopEnvelopeTicker();
      _isPlaying = false;
      _lastChunkCompletedAt = DateTime.now();

      if (_queue.isEmpty) {
        if (_isStreamFinished &&
            epoch == _stopEpoch &&
            !_cancelledTurnIds.contains(_currentAssistantTurnId)) {
          _notifyCompleted();
        }
        return;
      }

      // Tunggu jeda alami antar-kalimat sebelum memainkan chunk berikutnya tanpa race enqueueChunk
      _isAdvancingChunk = true;
      try {
        await Future.delayed(const Duration(milliseconds: CallConfig.interChunkPauseMs));
        if (epoch != _stopEpoch || _cancelledTurnIds.contains(_currentAssistantTurnId)) {
          return;
        }
      } finally {
        _isAdvancingChunk = false;
      }
      await _playNextChunk();
    });
  }

  /// Reset per-call turn tracking so a subsequent call starting at turn 1 is accepted.
  Future<void> resetForNewCall() async {
    await stop();
    _cancelledTurnIds.clear();
    _currentAssistantTurnId = 0;
  }

  /// Start a new assistant turn playback context
  Future<void> prepareNewAssistantTurn(int assistantTurnId) async {
    if (_currentAssistantTurnId != assistantTurnId) {
      await stop();
      _currentAssistantTurnId = assistantTurnId;
      _isStreamFinished = false;
      _lastChunkCompletedAt = null;
      _isAdvancingChunk = false;
    }
  }

  /// Enqueue an incoming TTS audio byte chunk with its time-aligned speech envelope
  void enqueueChunk({
    required Uint8List bytes,
    required int assistantTurnId,
    required int sequence,
    List<double> envelope = const [],
  }) {
    // Drop if turn has been cancelled or belongs to older assistant turn
    if (_cancelledTurnIds.contains(assistantTurnId) || assistantTurnId < _currentAssistantTurnId) {
      debugPrint('⚡ [AUDIO PLAYBACK DISCARDED]: Dropping chunk for cancelled/stale turn $assistantTurnId');
      return;
    }

    _currentAssistantTurnId = assistantTurnId;
    _queue.add(QueuedAudioChunk(
      bytes: bytes,
      assistantTurnId: assistantTurnId,
      sequence: sequence,
      envelope: envelope,
    ));

    if (!_isPlaying && !_isAdvancingChunk) {
      unawaited(_playNextChunk());
    }
  }

  /// Mark that backend finished streaming all TTS chunks for this assistant turn
  void markStreamFinished(int assistantTurnId) {
    if (assistantTurnId == _currentAssistantTurnId) {
      _isStreamFinished = true;
      if (!_isPlaying && !_isAdvancingChunk && _queue.isEmpty) {
        _notifyCompleted();
      }
    }
  }

  Future<void> _playNextChunk() async {
    if (_isPlaying || _isAdvancingChunk) return;

    if (_queue.isEmpty) {
      _isPlaying = false;
      if (_isStreamFinished) {
        _notifyCompleted();
      }
      return;
    }

    final nextChunk = _queue.removeFirst();

    // Check cancellation once more before playing
    if (_cancelledTurnIds.contains(nextChunk.assistantTurnId)) {
      await _playNextChunk();
      return;
    }

    final epoch = _stopEpoch;
    _isAdvancingChunk = true;

    try {
      // Pastikan jeda minimal antar kalimat jika chunk baru tiba terlambat
      if (_lastChunkCompletedAt != null) {
        final elapsed = DateTime.now().difference(_lastChunkCompletedAt!).inMilliseconds;
        if (elapsed < CallConfig.interChunkPauseMs) {
          await Future.delayed(Duration(milliseconds: CallConfig.interChunkPauseMs - elapsed));
          if (epoch != _stopEpoch || _cancelledTurnIds.contains(nextChunk.assistantTurnId)) {
            return;
          }
        }
      }

      if (epoch != _stopEpoch) return;

      _isPlaying = true;
      debugPrint('🔊 [AUDIO PLAYING CHUNK]: Turn ${nextChunk.assistantTurnId}, Seq ${nextChunk.sequence} (${nextChunk.bytes.length} bytes, ${nextChunk.envelope.length} env points)');
      _playbackStopwatch.reset();
      _playbackStopwatch.start();
      _startEnvelopeTicker(nextChunk.envelope);

      await _player.play(BytesSource(nextChunk.bytes));
    } catch (e) {
      debugPrint('⚠️ [AUDIO PLAY EXCEPTION]: $e');
      _stopEnvelopeTicker();
      _isPlaying = false;
      _isAdvancingChunk = false;
      await _playNextChunk();
      return;
    } finally {
      _isAdvancingChunk = false;
    }
  }

  void _startEnvelopeTicker(List<double> envelope) {
    _envelopeTimer?.cancel();
    if (envelope.isEmpty) {
      _envelopeTimer = Timer.periodic(const Duration(milliseconds: 30), (timer) {
        if (!_isPlaying) {
          _stopEnvelopeTicker();
          return;
        }
        final elapsedMs = _playbackStopwatch.elapsedMilliseconds;
        final t = elapsedMs / 1000.0;

        // Realistic speech cadence generator:
        // 1. Syllable pulse (3.8 Hz - 4.2 Hz, average Indonesian syllable pace: ~4 per second)
        final double syllablePhase = (t * 4.0 * 2 * math.pi);
        final double syllableRaw = (math.sin(syllablePhase) + 1.0) / 2.0;
        final double syllablePulse = math.pow(syllableRaw, 1.8).toDouble();

        // 2. Prosodic intonation sweep (0.7 Hz macro-envelope, simulating sentence rise and fall)
        final double intonationMacro = 0.55 + 0.45 * math.sin(t * 0.7 * 2 * math.pi);

        // 3. Syllabic stress variation (micro-variation between accented & unaccented syllables)
        final double stress = 0.75 + 0.25 * math.sin(t * 1.9 * 2 * math.pi);

        // 4. Harmonic richness and micro-articulation jitter
        final double jitter = 0.08 * math.sin(t * 9.5 * 2 * math.pi);

        // Combined dynamic vocal amplitude envelope
        final double dynamicLevel = ((syllablePulse * stress * intonationMacro) + jitter)
            .clamp(0.08, 0.95);

        if (!_soundLevelController.isClosed) {
          _soundLevelController.add(dynamicLevel);
        }
      });
      return;
    }

    _envelopeTimer = Timer.periodic(const Duration(milliseconds: 30), (timer) {
      if (!_isPlaying) {
        _stopEnvelopeTicker();
        return;
      }
      final elapsedMs = _playbackStopwatch.elapsedMilliseconds;
      // 50ms per envelope sample point
      final double sampleIndex = elapsedMs / 50.0;
      final int baseIdx = sampleIndex.floor();

      if (baseIdx < envelope.length) {
        final double frac = sampleIndex - baseIdx;
        final double v1 = envelope[baseIdx];
        final double v2 = (baseIdx + 1 < envelope.length) ? envelope[baseIdx + 1] : 0.0;
        final double level = v1 + (v2 - v1) * frac;
        if (!_soundLevelController.isClosed) {
          _soundLevelController.add(level.clamp(0.0, 1.0));
        }
      } else {
        if (!_soundLevelController.isClosed) {
          _soundLevelController.add(0.0);
        }
      }
    });
  }

  void _stopEnvelopeTicker() {
    _envelopeTimer?.cancel();
    _envelopeTimer = null;
    _playbackStopwatch.stop();
    if (!_soundLevelController.isClosed) {
      _soundLevelController.add(0.0);
    }
  }

  void _notifyCompleted() {
    final finishedTurn = _currentAssistantTurnId;
    debugPrint('✅ [AUDIO PLAYBACK COMPLETED]: All audio for turn $finishedTurn finished playing.');
    if (!_playbackCompletedController.isClosed) {
      _playbackCompletedController.add(finishedTurn);
    }
  }

  /// Immediately stop playback, flush audio queue, and invalidate current assistant turn
  Future<void> stop() async {
    _stopEpoch++;
    _stopEnvelopeTicker();
    if (_currentAssistantTurnId > 0) {
      _cancelledTurnIds.add(_currentAssistantTurnId);
    }
    _queue.clear();
    _isPlaying = false;
    _isAdvancingChunk = false;
    _isStreamFinished = false;
    _lastChunkCompletedAt = null;

    try {
      await _player.stop();
    } catch (e) {
      debugPrint('⚠️ [AUDIO STOP EXCEPTION]: $e');
    }
  }

  /// Toggle or set speakerphone / earpiece routing
  Future<void> setSpeakerphoneOn(bool enabled) async {
    try {
      await AudioPlayer.global.setAudioContext(
        AudioContext(
          android: AudioContextAndroid(
            isSpeakerphoneOn: enabled,
            stayAwake: true,
            contentType: AndroidContentType.speech,
            usageType: AndroidUsageType.voiceCommunication,
            audioFocus: AndroidAudioFocus.gainTransientMayDuck,
          ),
          iOS: AudioContextIOS(
            category: AVAudioSessionCategory.playAndRecord,
            options: enabled
                ? const {
                    AVAudioSessionOptions.defaultToSpeaker,
                    AVAudioSessionOptions.allowBluetooth,
                  }
                : const {
                    AVAudioSessionOptions.allowBluetooth,
                  },
          ),
        ),
      );
      debugPrint('🔊 [SPEAKERPHONE TOGGLED]: enabled = $enabled');
    } catch (e) {
      debugPrint('⚠️ [SET SPEAKERPHONE ERROR]: $e');
    }
  }

  void clearQueue() {
    _queue.clear();
  }

  void dispose() {
    stop();
    _player.dispose();
    _playbackCompletedController.close();
    _soundLevelController.close();
  }
}
