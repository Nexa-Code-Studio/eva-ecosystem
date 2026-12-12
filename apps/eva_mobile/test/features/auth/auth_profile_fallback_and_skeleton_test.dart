import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:eva_mobile/config/app_config.dart';
import 'package:eva_mobile/features/auth/data/repositories/auth_repository_impl.dart';
import 'package:eva_mobile/features/auth/domain/entities/emergency_contact_entity.dart';
import 'package:eva_mobile/features/auth/domain/entities/user_entity.dart';
import 'package:eva_mobile/features/auth/domain/repositories/auth_repository.dart';
import 'package:eva_mobile/features/auth/presentation/providers/auth_provider.dart';
import 'package:eva_mobile/features/auth/presentation/screens/profile_screen.dart';
import 'package:eva_mobile/features/chat/domain/entities/conversation_entity.dart';
import 'package:eva_mobile/features/chat/domain/entities/chat_message_entity.dart';
import 'package:eva_mobile/features/chat/domain/repositories/chat_repository.dart';
import 'package:eva_mobile/features/chat/presentation/providers/chat_provider.dart';
import 'package:eva_mobile/features/diary/domain/entities/diary_entry_entity.dart';
import 'package:eva_mobile/features/diary/domain/repositories/diary_repository.dart';
import 'package:eva_mobile/features/diary/presentation/providers/diary_provider.dart';
import 'package:eva_mobile/features/home/presentation/widgets/profile_dropdown_modal.dart';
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

class _EmptyChatRepository implements ChatRepository {
  @override
  Future<List<ConversationEntity>> getConversations() async => const [];

  @override
  Future<ConversationEntity?> getConversationById(String id) async => null;

  @override
  Future<ChatMessageEntity> sendMessage(String conversationId, String text) =>
      throw UnimplementedError();

  @override
  Stream<String> streamConversationSummary(String conversationId) => const Stream.empty();
}

class _EmptyDiaryRepository implements DiaryRepository {
  @override
  Future<List<DiaryEntryEntity>> getDiaryEntries({String? moodFilter, String? searchQuery}) async =>
      const [];

  @override
  Future<DiaryEntryEntity?> getDiaryEntryById(String id) async => null;

  @override
  Future<DiaryEntryEntity?> getTodayDiary() async => null;

  @override
  Future<DiaryEntryEntity?> generateTodayDiary() async => null;

  @override
  Future<DiaryEntryEntity> createDiaryEntry(String content, String moodTag) =>
      throw UnimplementedError();

  @override
  Future<void> deleteDiaryEntry(String id) async {}
}

void main() {
  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    await AppConfig.clearToken();
    AppConfig.useMockData = false;
  });

  group('Identity helper & fallback removal', () {
    test('computeUserInitials handles multi-word, single-word, and empty names safely', () {
      expect(computeUserInitials('Oktavian Eka'), 'OE');
      expect(computeUserInitials('Nadia'), 'NA');
      expect(computeUserInitials('   '), '');
      expect(computeUserInitials(null), '');
    });

    test('AppConfig returns null for empty profile metadata instead of Samsul dummy defaults', () async {
      SharedPreferences.setMockInitialValues({});
      expect(await AppConfig.getUserName(), isNull);
      expect(await AppConfig.getUserEmail(), isNull);
      expect(await AppConfig.getUserPhone(), isNull);
      expect(await AppConfig.getUserGender(), isNull);
      expect(await AppConfig.getUserBirthDate(), isNull);
    });

    test('authRepositoryProvider uses remote repository when useMockData is false', () {
      AppConfig.useMockData = false;
      final container = ProviderContainer();
      addTearDown(container.dispose);

      final repo = container.read(authRepositoryProvider);
      expect(repo, isA<AuthRepositoryImpl>());
    });
  });

  group('ProfileScreen & ProfileDropdownModal skeleton & retry UI', () {
    testWidgets('ProfileScreen shows SkeletonShimmerHost while loading empty cache and hides Samsul/dummy',
        (tester) async {
      final completer = Completer<UserEntity?>();
      final authRepo = _TestAuthRepository(() => completer.future);

      tester.view.physicalSize = const Size(800, 1400);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authRepositoryProvider.overrideWithValue(authRepo),
            chatRepositoryProvider.overrideWithValue(_EmptyChatRepository()),
            diaryRepositoryProvider.overrideWithValue(_EmptyDiaryRepository()),
          ],
          child: const MaterialApp(home: ProfileScreen()),
        ),
      );

      await tester.pump();
      await tester.pump(const Duration(milliseconds: 50));

      expect(find.byType(SkeletonShimmerHost), findsWidgets);
      expect(find.textContaining('Samsul'), findsNothing);
      expect(find.text('samsul@gmail.com'), findsNothing);
      expect(find.text('Pengguna EVA'), findsNothing);

      completer.complete(
        const UserEntity(id: 'u1', name: 'Nadia Putri', email: 'nadia@eva.ai'),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect(find.byType(SkeletonShimmerHost), findsNothing);
      expect(find.text('Nadia Putri'), findsWidgets);
      expect(find.text('nadia@eva.ai'), findsWidgets);
    });

    testWidgets('ProfileScreen shows error and Muat ulang retry when /auth/me fails on empty cache',
        (tester) async {
      int calls = 0;
      final authRepo = _TestAuthRepository(() async {
        calls++;
        if (calls == 1) throw Exception('timeout');
        return const UserEntity(id: 'u1', name: 'Oktavian Eka', email: 'oktavian@eva.ai');
      });

      tester.view.physicalSize = const Size(800, 1400);
      tester.view.devicePixelRatio = 1.0;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);

      await tester.pumpWidget(
        ProviderScope(
          overrides: [
            authRepositoryProvider.overrideWithValue(authRepo),
            chatRepositoryProvider.overrideWithValue(_EmptyChatRepository()),
            diaryRepositoryProvider.overrideWithValue(_EmptyDiaryRepository()),
          ],
          child: const MaterialApp(home: ProfileScreen()),
        ),
      );

      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect(find.byType(SkeletonShimmerHost), findsNothing);
      expect(find.text('Gagal memuat profil'), findsOneWidget);
      expect(find.text('Muat ulang'), findsOneWidget);
      expect(find.text('samsul@gmail.com'), findsNothing);
      expect(find.text('Pengguna EVA'), findsNothing);

      await tester.tap(find.text('Muat ulang'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 100));

      expect(find.text('Oktavian Eka'), findsWidgets);
      expect(find.text('oktavian@eva.ai'), findsWidgets);
    });

    testWidgets('ProfileDropdownModal renders skeleton when loading and retry action on failure',
        (tester) async {
      bool retried = false;

      await tester.pumpWidget(
        ProviderScope(
          child: MaterialApp(
            home: Scaffold(
              body: ProfileDropdownModal(
                userName: '',
                userEmail: '',
                coinBalance: 0,
                isUserLoading: true,
                onProfileTap: () {},
                onEmergencyContactsTap: () {},
                onSettingsTap: () {},
                onLogoutTap: () {},
              ),
            ),
          ),
        ),
      );

      await tester.pump();
      expect(find.byType(SkeletonShimmerHost), findsOneWidget);
      expect(find.text('SA'), findsNothing);

      await tester.pumpWidget(
        ProviderScope(
          child: MaterialApp(
            home: Scaffold(
              body: ProfileDropdownModal(
                userName: '',
                userEmail: '',
                coinBalance: 0,
                isUserLoading: false,
                onRetryUser: () => retried = true,
                onProfileTap: () {},
                onEmergencyContactsTap: () {},
                onSettingsTap: () {},
                onLogoutTap: () {},
              ),
            ),
          ),
        ),
      );

      await tester.pump();
      expect(find.byType(SkeletonShimmerHost), findsNothing);
      expect(find.text('Gagal memuat profil'), findsOneWidget);
      expect(find.text('Muat ulang'), findsOneWidget);

      await tester.tap(find.text('Muat ulang'));
      expect(retried, isTrue);
    });
  });
}
