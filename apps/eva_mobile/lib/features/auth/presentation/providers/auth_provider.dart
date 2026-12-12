import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:eva_mobile/config/app_config.dart';
import '../../domain/repositories/auth_repository.dart';
import '../../domain/entities/user_entity.dart';
import '../../domain/entities/emergency_contact_entity.dart';
import '../../data/datasources/mock_auth_datasource.dart';
import '../../data/datasources/remote_auth_datasource.dart';
import '../../data/repositories/auth_repository_impl.dart';

class CachedUserInfo {
  final String? name;
  final String? email;

  const CachedUserInfo({this.name, this.email});

  bool get hasName => name != null && name!.isNotEmpty;
}

/// Computes up to two uppercase initials from a non-empty user name, or '' when unavailable.
String computeUserInitials(String? name) {
  final trimmed = (name ?? '').trim();
  if (trimmed.isEmpty) return '';
  final parts = trimmed.split(RegExp(r'\s+'));
  if (parts.length >= 2 && parts[0].isNotEmpty && parts[1].isNotEmpty) {
    return '${parts[0][0]}${parts[1][0]}'.toUpperCase();
  }
  return parts[0].substring(0, parts[0].length >= 2 ? 2 : 1).toUpperCase();
}

/// Reads locally cached user identity without synthesizing placeholder names or demo emails.
Future<CachedUserInfo> readCachedUserInfo() async {
  final rawName = await AppConfig.getUserName();
  final rawEmail = await AppConfig.getUserEmail();
  final name = (rawName != null && rawName.trim().isNotEmpty) ? rawName.trim() : null;
  final email = (rawEmail != null && rawEmail.trim().isNotEmpty) ? rawEmail.trim() : null;
  return CachedUserInfo(name: name, email: email);
}

/// Fetches the authenticated user from [repo] and updates local identity cache on success.
Future<UserEntity?> fetchAndCacheCurrentUser(AuthRepository repo) async {
  final user = await repo.getCurrentUser();
  if (user != null && user.name.trim().isNotEmpty) {
    await AppConfig.setUserInfo(
      name: user.name.trim(),
      email: user.email.trim(),
    );
  }
  return user;
}

final authRepositoryProvider = Provider<AuthRepository>((ref) {
  if (AppConfig.useMockData) {
    return AuthRepositoryImpl(MockAuthDataSource());
  }
  // Never fall back to MockAuthDataSource ("Samsul") in live or hybrid builds.
  return AuthRepositoryImpl(RemoteAuthDataSource());
});

final currentUserProvider = FutureProvider<UserEntity?>((ref) async {
  final repo = ref.watch(authRepositoryProvider);
  return repo.getCurrentUser();
});

final emergencyContactsProvider = FutureProvider<List<EmergencyContactEntity>>((ref) async {
  final repo = ref.watch(authRepositoryProvider);
  return repo.getEmergencyContacts();
});
