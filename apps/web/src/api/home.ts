import { API_DASHBOARD } from '@/config/api'
import { apiFetch, readJson } from '@/api/http'
import { trackLoading } from '@/utils/loadingTracker'

export type HomeMember = {
  id: string
  name: string
  initial: string
  role: 'admin' | 'member'
}

export type HomeRoom = {
  id: string
  label: string
}

export type HomeProfile = {
  id: string
  name: string
  timezone: string
  simulation_scene: string | null
  members: HomeMember[]
  rooms: HomeRoom[]
}

export async function fetchHome(homeId?: string): Promise<HomeProfile> {
  return trackLoading(
    (async () => {
      const response = await apiFetch(`${API_DASHBOARD}/home${homeId ? `?home_id=${encodeURIComponent(homeId)}` : ''}`, { skipAuth: true })
      return readJson<HomeProfile>(response)
    })(),
  )
}

export type HomeSummary = { id: string; name: string; active: boolean; timezone: string; simulation_scene: string | null }
export async function fetchHomes(): Promise<HomeSummary[]> {
  return readJson<HomeSummary[]>(await apiFetch(`${API_DASHBOARD}/homes`, { skipAuth: true }))
}
