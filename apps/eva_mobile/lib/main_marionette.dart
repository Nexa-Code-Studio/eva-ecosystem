import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:google_fonts/google_fonts.dart';
import 'package:marionette_flutter/marionette_flutter.dart';

import 'main.dart';

/// Dedicated debug/profile entrypoint for Marionette visual QA sessions.
///
/// Keeps `lib/main.dart` isolated from Marionette in release builds and
/// standard `flutter test` runs. Launch with:
/// `flutter run -t lib/main_marionette.dart --dart-define=USE_MOCK_DATA=true`
void main() {
  if (!kReleaseMode) {
    final logCollector = PrintLogCollector();
    final originalDebugPrint = debugPrint;
    debugPrint = (String? message, {int? wrapWidth}) {
      if (message != null) {
        logCollector.addLog(message);
      }
      originalDebugPrint(message, wrapWidth: wrapWidth);
    };

    MarionetteBinding.ensureInitialized(
      MarionetteConfiguration(logCollector: logCollector),
    );
  } else {
    WidgetsFlutterBinding.ensureInitialized();
  }

  GoogleFonts.pendingFonts([
    GoogleFonts.inter(),
  ]);

  runApp(
    !kReleaseMode
        ? const MarionetteDeviceConfig(
            child: ProviderScope(child: EvaApp()),
          )
        : const ProviderScope(child: EvaApp()),
  );
}
