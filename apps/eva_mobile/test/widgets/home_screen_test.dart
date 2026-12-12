import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:eva_mobile/config/app_config.dart';
import 'package:eva_mobile/features/auth/domain/entities/emergency_contact_entity.dart';
import 'package:eva_mobile/features/auth/domain/entities/user_entity.dart';
import 'package:eva_mobile/features/auth/domain/repositories/auth_repository.dart';
import 'package:eva_mobile/features/auth/presentation/providers/auth_provider.dart';
import 'package:eva_mobile/features/home/presentation/screens/home_screen.dart';
import 'package:eva_mobile/features/recommendations/domain/entities/recommendation_entity.dart';
import 'package:eva_mobile/features/recommendations/domain/repositories/recommendation_repository.dart';
import 'package:eva_mobile/features/recommendations/presentation/providers/recommendation_provider.dart';
import 'package:eva_mobile/widgets/skeleton_shimmer.dart';

class _TestAuthRepository implements AuthRepository {
  final Future<UserEntity?> Function() onGetCurrentUser;

  _TestAuthRepository(this.onGetCurrentUser);

  @override
  Future<UserEntity?> getCurrentUser() => onGetCurrentUser();

  @override
  Future<UserEntity> login(String email, String password) => throw UnimplementedError();

  @override
  Future<UserEntity> register(String name, String email, String password) =>
      throw UnimplementedError();

  @override
  Future<bool> checkEmailAvailability(String email) async => true;

  @override
  Future<void> logout() async {}

  @override
  Future<List<EmergencyContactEntity>> getEmergencyContacts() async => const [];

  @override
  Future<EmergencyContactEntity> addEmergencyContact(EmergencyContactEntity contact) =>
      throw UnimplementedError();

  @override
  Future<void> deleteEmergencyContact(String id) async {}
}

class _TestRecommendationRepository implements RecommendationRepository {
  @override
  Future<List<RecommendationEntity>> getRecommendations() async => const [];

  @override
  Future<Map<String, dynamic>> getTodayRecommendation() async => {
        'conditionLabel': 'Fokus: Relaksasi & Perawatan Diri',
        'conditionReason': 'Menjaga ritme emosi dan ketenangan pikiran harian',
        'severityLevel': 'Normal',
        'isCrisis': false,
        'todayActivity': {
          'id': '1',
          'title': 'Latihan Pernapasan 4-7-8',
          'category': 'Mindfulness',
          'targetCondition': 'stress',
          'duration': '3 menit',
          'difficulty': 'Pemula',
          'description': 'Tarik napas dalam 4 detik, tahan 7 detik, lalu hembuskan 8 detik.',
          'instructions': ['Duduk dengan nyaman dan punggung tegak.'],
          'rationale': 'Mengaktifkan respons relaksasi parasimpatik.',
          'isCompleted': false,
        },
        'alternatives': [
          {
            'id': '2',
            'title': 'Teknik Grounding 5-4-3-2-1',
            'category': 'CBT',
            'targetCondition': 'anxiety',
            'duration': '5 menit',
            'difficulty': 'Pemula',
            'description': 'Sadarilah 5 hal yang kamu lihat.',
            'isCompleted': false,
          },
        ],
      };

  @override
  Future<void> markAsCompleted(String id) async {}
}

void main() {
  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    await AppConfig.clearToken();
    AppConfig.useMockData = false;
  });

  testWidgets(
      'HomeScreen renders psychological header, AI insight, 3-pillar progress, and tailored recommendation',
      (tester) async {
    SharedPreferences.setMockInitialValues({});

    tester.view.physicalSize = const Size(800, 1400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);

    int navigatedTab = -1;
    final authRepo = _TestAuthRepository(
      () async => const UserEntity(
        id: 'u_1',
        name: 'Oktavian Eka',
        email: 'oktavian@eva.ai',
      ),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authRepositoryProvider.overrideWithValue(authRepo),
          recommendationRepositoryProvider.overrideWithValue(
            _TestRecommendationRepository(),
          ),
        ],
        child: MaterialApp(
          routes: {
            '/chat': (context) => const Scaffold(body: Text('Chat Screen')),
            '/profile': (context) => const Scaffold(body: Text('Profile Screen')),
            '/diary': (context) => const Scaffold(body: Text('Diary Screen')),
            '/monitoring': (context) => const Scaffold(body: Text('Monitoring Screen')),
            '/recommendation': (context) => const Scaffold(body: Text('Recommendation Screen')),
          },
          home: HomeScreen(
            onNavigateTab: (tab) => navigatedTab = tab,
          ),
        ),
      ),
    );

    // Initial pump and wait for microtasks
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    // 1. Brand Header removed per UI design
    expect(find.text('EVA'), findsNothing);

    // 2. Greeting & Insight Card (real user, never fallback Samsul / Sahabat EVA)
    expect(find.text('Halo, Oktavian Eka!'), findsOneWidget);
    expect(find.textContaining('Samsul'), findsNothing);
    expect(find.textContaining('Sahabat EVA'), findsNothing);
    expect(find.text('CATATAN DARI EVA'), findsOneWidget);

    // 3. Quick Action Shortcuts
    expect(find.text('Curhat ke EVA'), findsOneWidget);
    expect(find.text('Jurnal Refleksi AI'), findsOneWidget);
    expect(find.text('Asesmen DASS-21'), findsOneWidget);

    // 4. 3-Pillar Daily Therapeutic Progress
    expect(find.text('Perawatan Diri'), findsOneWidget);
    expect(find.text('Sesi Curhat Bersama Eva'), findsOneWidget);
    expect(find.text('Refleksi Jurnal Harian'), findsOneWidget);
    expect(find.text('Latihan Relaksasi & Koping'), findsOneWidget);

    // 5. Clinically-Informed Recommendation Section
    expect(find.text('Aktivitas Pilihan Hari Ini'), findsOneWidget);
    expect(find.text('Fokus: Relaksasi & Perawatan Diri'), findsOneWidget);
    expect(find.text('Lihat Semua'), findsOneWidget);
    expect(find.text('Mulai Latihan'), findsOneWidget);
    expect(find.text('Tandai'), findsOneWidget);
    expect(find.text('Latihan Pernapasan 4-7-8'), findsOneWidget);
    expect(find.text('0/3 Selesai'), findsOneWidget);

    // 6. Test toggling recommendation completion
    await tester.tap(find.text('Tandai'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    // Verify progress updated (Pillar 3 now completed)
    expect(find.text('1/3 Selesai'), findsOneWidget);
    // Verify it automatically advances to the next incomplete recommendation
    expect(find.text('Teknik Grounding 5-4-3-2-1'), findsOneWidget);

    // 7. Test opening detail modal via 'Mulai Latihan'
    await tester.tap(find.text('Mulai Latihan'));
    await tester.pumpAndSettle();
    expect(find.text('Langkah-Langkah yang Perlu Dilakukan:'), findsOneWidget);

    // Close modal via modal button
    await tester.tap(find.descendant(
      of: find.byType(ElevatedButton),
      matching: find.text('Saya Sudah Melakukan Latihan Ini'),
    ));
    await tester.pumpAndSettle();

    // 8. Test Tab Navigation from Quick Action
    await tester.tap(find.text('Jurnal Refleksi AI'));
    expect(navigatedTab, 1);
  });

  testWidgets('Tapping profile avatar opens dropdown modal with items', (WidgetTester tester) async {
    final authRepo = _TestAuthRepository(
      () async => const UserEntity(
        id: 'u_1',
        name: 'Oktavian Eka',
        email: 'oktavian@eva.ai',
      ),
    );

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authRepositoryProvider.overrideWithValue(authRepo),
          recommendationRepositoryProvider.overrideWithValue(
            _TestRecommendationRepository(),
          ),
        ],
        child: const MaterialApp(
          home: HomeScreen(),
        ),
      ),
    );

    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    // Find profile avatar container with circle shape
    final avatarFinder = find.byWidgetPredicate(
      (widget) =>
          widget is Container &&
          widget.decoration is BoxDecoration &&
          (widget.decoration as BoxDecoration).shape == BoxShape.circle,
    );
    expect(avatarFinder, findsWidgets);

    await tester.tap(avatarFinder.first);
    await tester.pumpAndSettle();

    // Verify modal dropdown items
    expect(find.text('Oktavian Eka'), findsOneWidget);
    expect(find.text('Profil Pengguna'), findsOneWidget);
    expect(find.text('Kontak Darurat'), findsOneWidget);
    expect(find.text('Pengaturan'), findsOneWidget);
    expect(find.text('Keluar Akun'), findsOneWidget);
  });

  testWidgets('HomeScreen shows SkeletonShimmerHost while loading empty cache then renders user name',
      (tester) async {
    final completer = Completer<UserEntity?>();
    final authRepo = _TestAuthRepository(() => completer.future);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authRepositoryProvider.overrideWithValue(authRepo),
          recommendationRepositoryProvider.overrideWithValue(
            _TestRecommendationRepository(),
          ),
        ],
        child: const MaterialApp(
          home: HomeScreen(),
        ),
      ),
    );

    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    expect(find.byType(SkeletonShimmerHost), findsOneWidget);
    expect(find.textContaining('Samsul'), findsNothing);
    expect(find.textContaining('Sahabat EVA'), findsNothing);

    completer.complete(
      const UserEntity(id: 'u_2', name: 'Nadia Putri', email: 'nadia@eva.ai'),
    );
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect(find.byType(SkeletonShimmerHost), findsNothing);
    expect(find.text('Halo, Nadia Putri!'), findsOneWidget);
  });

  testWidgets('HomeScreen shows retry state without Samsul/dummy when /auth/me fails on empty cache',
      (tester) async {
    int attempts = 0;
    final authRepo = _TestAuthRepository(() async {
      attempts++;
      if (attempts == 1) {
        throw Exception('network timeout');
      }
      return const UserEntity(id: 'u_3', name: 'Oktavian Eka', email: 'oktavian@eva.ai');
    });

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authRepositoryProvider.overrideWithValue(authRepo),
          recommendationRepositoryProvider.overrideWithValue(
            _TestRecommendationRepository(),
          ),
        ],
        child: const MaterialApp(
          home: HomeScreen(),
        ),
      ),
    );

    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect(find.byType(SkeletonShimmerHost), findsNothing);
    expect(find.text('Profil belum termuat'), findsOneWidget);
    expect(find.text('Muat ulang profil'), findsOneWidget);
    expect(find.textContaining('Samsul'), findsNothing);
    expect(find.textContaining('Sahabat EVA'), findsNothing);

    await tester.tap(find.text('Muat ulang profil'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect(find.text('Halo, Oktavian Eka!'), findsOneWidget);
  });

  testWidgets('HomeScreen displays cached user name immediately without skeleton shimmer',
      (tester) async {
    SharedPreferences.setMockInitialValues({'user_name': 'Nadia Putri', 'user_email': 'nadia@eva.ai'});
    final completer = Completer<UserEntity?>();
    final authRepo = _TestAuthRepository(() => completer.future);

    await tester.pumpWidget(
      ProviderScope(
        overrides: [
          authRepositoryProvider.overrideWithValue(authRepo),
          recommendationRepositoryProvider.overrideWithValue(
            _TestRecommendationRepository(),
          ),
        ],
        child: const MaterialApp(
          home: HomeScreen(),
        ),
      ),
    );

    await tester.pump();
    await tester.pump(const Duration(milliseconds: 50));

    expect(find.byType(SkeletonShimmerHost), findsNothing);
    expect(find.text('Halo, Nadia Putri!'), findsOneWidget);
  });
}

