import type { IPortalDataSource } from '@/services/contracts/portalDataSource'
import { RemotePortalDataSource } from '@/services/remote/remotePortalDataSource'
import { PORTAL_DB_CHANGE_EVENT } from './emptyDatabase'
import type { PortalDatabase, PortalSession } from '@/types/domain/portal'

const activeDataSource: IPortalDataSource = new RemotePortalDataSource()

export const STORAGE_KEY = activeDataSource.storageKey
export const SESSION_KEY = activeDataSource.sessionKey
export const CHANGE_EVENT = PORTAL_DB_CHANGE_EVENT

export function getActivePortalDataSource(): IPortalDataSource {
  return activeDataSource
}

export function loadPortalDb(): PortalDatabase {
  return activeDataSource.loadSnapshot()
}

export function savePortalDb(db: PortalDatabase): void {
  activeDataSource.saveSnapshot(db)
}

export function getPortalSession(): PortalSession | null {
  return activeDataSource.getSession()
}

export function setPortalSession(session: PortalSession | null): void {
  activeDataSource.setSession(session)
}
