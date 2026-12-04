import { getActivePortalDataSource } from './storage'
import type {
  AdminCoinTopupRequestDto,
  AdminCoinTopupResultDto,
  AdminUserCoinAdjustRequestDto,
  CreateFaqRequestDto,
  PublicFaqsResultDto,
  UpdateCoinEconomyConfigRequestDto,
  UpdateCrisisConfigRequestDto,
  UpdateFaqRequestDto,
  UpsertCoinPackageRequestDto,
} from '@/types/api/contracts'
import type { DailyPoint } from '@/types/domain/dashboard'
import type {
  CoinEconomyConfig,
  CoinPackage,
  CoinTopupTransaction,
  ConsultationSessionMonitoring,
  CrisisConfig,
  FaqEntry,
  GeneralAppUser,
} from '@/types/portal'

export async function fetchCrisisConfig(): Promise<CrisisConfig> {
  return getActivePortalDataSource().fetchCrisisConfig()
}

export async function updateCrisisConfig(
  updates: UpdateCrisisConfigRequestDto,
): Promise<CrisisConfig> {
  return getActivePortalDataSource().updateCrisisConfig(updates)
}

export async function fetchPublicFaqs(): Promise<PublicFaqsResultDto> {
  return getActivePortalDataSource().fetchPublicFaqs()
}

export async function fetchAdminFaqs(): Promise<FaqEntry[]> {
  return getActivePortalDataSource().fetchAdminFaqs()
}

export async function addFaqEntry(input: CreateFaqRequestDto): Promise<FaqEntry> {
  return getActivePortalDataSource().createFaqEntry(input)
}

export async function updateFaqEntry(
  id: string,
  input: UpdateFaqRequestDto,
): Promise<FaqEntry> {
  return getActivePortalDataSource().updateFaqEntry(id, input)
}

export async function toggleFaqPublished(id: string): Promise<FaqEntry> {
  return getActivePortalDataSource().toggleFaqPublished(id)
}

export async function deleteFaqEntry(id: string): Promise<void> {
  return getActivePortalDataSource().deleteFaqEntry(id)
}

export async function fetchCoinEconomyConfig(): Promise<CoinEconomyConfig> {
  return getActivePortalDataSource().fetchCoinEconomyConfig()
}

export async function updateCoinEconomyConfig(
  updates: UpdateCoinEconomyConfigRequestDto,
): Promise<CoinEconomyConfig> {
  return getActivePortalDataSource().updateCoinEconomyConfig(updates)
}

export async function fetchCoinPackages(): Promise<CoinPackage[]> {
  return getActivePortalDataSource().fetchCoinPackages()
}

export async function upsertCoinPackage(
  input: UpsertCoinPackageRequestDto,
): Promise<CoinPackage> {
  return getActivePortalDataSource().upsertCoinPackage(input)
}

export async function deleteCoinPackage(packageId: string): Promise<void> {
  return getActivePortalDataSource().deleteCoinPackage(packageId)
}

export async function toggleCoinPackageActive(packageId: string): Promise<CoinPackage> {
  return getActivePortalDataSource().toggleCoinPackageActive(packageId)
}

export async function fetchConsultationSessions(): Promise<ConsultationSessionMonitoring[]> {
  return getActivePortalDataSource().fetchConsultationSessions()
}

export async function fetchDashboardTrends(days = 60): Promise<DailyPoint[]> {
  return getActivePortalDataSource().fetchDashboardTrends(days)
}

export async function fetchAdminUsers(): Promise<GeneralAppUser[]> {
  return getActivePortalDataSource().fetchAdminUsers()
}

export async function fetchCoinTransactions(): Promise<CoinTopupTransaction[]> {
  return getActivePortalDataSource().fetchCoinTransactions()
}

export async function topUpUserCoins(
  payload: AdminCoinTopupRequestDto,
): Promise<AdminCoinTopupResultDto> {
  return getActivePortalDataSource().topUpUserCoins(payload)
}

export async function adjustUserCoins(
  payload: AdminUserCoinAdjustRequestDto,
): Promise<AdminCoinTopupResultDto> {
  return getActivePortalDataSource().adjustUserCoins(payload)
}
