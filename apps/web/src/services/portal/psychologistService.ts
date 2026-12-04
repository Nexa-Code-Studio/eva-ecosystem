import { getActivePortalDataSource } from './storage'
import type {
  AdminPsychologistCoinAdjustRequestDto,
  AdminPsychologistCoinAdjustResultDto,
  RegisterPsychologistRequestDto,
  SubmitPsychologistApplicationResultDto,
  VerifyPsychologistRequestDto,
} from '@/types/api/contracts'
import type {
  Psychologist,
  PsychologistCoinTransaction,
} from '@/types/domain/portal'

export async function registerPsychologistApplication(
  payload: RegisterPsychologistRequestDto,
): Promise<SubmitPsychologistApplicationResultDto> {
  try {
    const psychologist = await getActivePortalDataSource().registerPsychologist(payload)
    return { ok: true, psychologist }
  } catch (err) {
    return {
      ok: false,
      error:
        err instanceof Error
          ? err.message
          : 'Gagal mengirim pendaftaran psikolog. Silakan periksa kembali data Anda.',
    }
  }
}

export async function fetchAdminPsychologists(): Promise<Psychologist[]> {
  return getActivePortalDataSource().fetchAdminPsychologists()
}

export async function fetchAdminPsychologistTransactions(
  psychologistId: string,
): Promise<PsychologistCoinTransaction[]> {
  return getActivePortalDataSource().fetchAdminPsychologistTransactions(psychologistId)
}

export async function adjustPsychologistCoins(
  payload: AdminPsychologistCoinAdjustRequestDto,
): Promise<AdminPsychologistCoinAdjustResultDto> {
  return getActivePortalDataSource().adjustPsychologistCoins(payload)
}

export async function reviewPsychologistVerification(
  psychologistId: string,
  payload: VerifyPsychologistRequestDto,
): Promise<Psychologist> {
  return getActivePortalDataSource().verifyPsychologist(psychologistId, payload)
}

export async function suspendPsychologistAccount(
  id: string,
  notes?: string,
): Promise<Psychologist> {
  return getActivePortalDataSource().updatePsychologistAccountStatus(id, 'suspended', notes)
}

export async function reactivatePsychologistAccount(
  id: string,
  notes?: string,
): Promise<Psychologist> {
  return getActivePortalDataSource().updatePsychologistAccountStatus(id, 'verified', notes)
}

export async function togglePsychologistDocumentVerified(
  psychologistId: string,
  docIdOrType: string,
): Promise<Psychologist> {
  return getActivePortalDataSource().togglePsychologistDocumentVerified(
    psychologistId,
    docIdOrType,
  )
}
