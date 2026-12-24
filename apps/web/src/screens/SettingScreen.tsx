import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { TabletScreen } from '@/components/layout/TabletScreen'
import { useSession } from '@/context/SessionContext'
import { useToast } from '@/context/ToastContext'
import { MockPanel } from '@/screens/MockPanel'
import { HitlSettingsPanel } from '@/screens/HitlSettingsPanel'
import { SpeechSettingsPanel } from '@/screens/SpeechSettingsPanel'
import { LLMSettingsPanel } from '@/screens/LLMSettingsPanel'
import { HomesPanel } from '@/screens/HomesPanel'
import { InventoryPanel } from '@/screens/InventoryPanel'
import {
  createUser,
  deleteUser,
  fetchUsers,
  updateUser,
  type UserProfile,
} from '@/api/users'

import { ProfilePanel } from '@/screens/ProfilePanel'
import { SystemPanel } from '@/screens/SystemPanel'
import { ActivityPanel } from '@/screens/ActivityPanel'
import { PinField } from '@/components/PinField'
export function SettingScreen() {
  const { showToast } = useToast()
  const { session, isAdmin, members, homeLoading, homeError, reloadHome } = useSession()
  const [searchParams, setSearchParams] = useSearchParams()
  const requested = searchParams.get('tab') || 'general'
  const activeTab = requested === 'homes' ? 'system' : requested
  const [managedUsers, setManagedUsers] = useState<UserProfile[]>([])
  const [editingUser, setEditingUser] = useState<UserProfile | null>(null)
  const [showUserForm, setShowUserForm] = useState(false)
  const [userForm, setUserForm] = useState({ name: '', email: '', phone: '', role: 'member' as 'admin' | 'member', pin: '' })

  const loadUsers = async () => {
    if (isAdmin) setManagedUsers(await fetchUsers())
  }

  useEffect(() => {
    if (!session) return
    if (!isAdmin) return
    void fetchUsers().then(setManagedUsers).catch((error: unknown) =>
      showToast(error instanceof Error ? error.message : 'Không tải được hồ sơ', 'error'),
    )
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.memberId, isAdmin])

  const openCreateUser = () => {
    setEditingUser(null)
    setUserForm({ name: '', email: '', phone: '', role: 'member', pin: '' })
    setShowUserForm(true)
  }

  const openEditUser = (user: UserProfile) => {
    setEditingUser(user)
    setUserForm({ name: user.name, email: user.email ?? '', phone: user.phone ?? '', role: user.role, pin: '' })
    setShowUserForm(true)
  }

  const saveUser = async () => {
    try {
      const payload = { ...userForm, email: userForm.email || null, phone: userForm.phone || null }
      if (editingUser) {
        await updateUser(editingUser.id, { ...payload, pin: payload.pin || undefined })
      } else {
        if (!/^\d{4}$/.test(payload.pin)) throw new Error('PIN phải gồm đúng 4 chữ số')
        await createUser({ ...payload, pin: payload.pin })
      }
      await loadUsers()
      await reloadHome()
      setShowUserForm(false)
      showToast(editingUser ? 'Đã cập nhật thành viên' : 'Đã thêm thành viên', 'success')
    } catch (error) {
      showToast(error instanceof Error ? error.message : 'Không lưu được thành viên', 'error')
    }
  }

  const removeUser = async (user: UserProfile) => {
    if (!window.confirm(`Xóa thành viên “${user.name}”?`)) return
    try {
      await deleteUser(user.id)
      await loadUsers()
      await reloadHome()
      showToast('Đã xóa thành viên', 'success')
    } catch (error) {
      showToast(error instanceof Error ? error.message : 'Không xóa được thành viên', 'error')
    }
  }

  const displayedMembers = isAdmin && managedUsers.length > 0 ? managedUsers : members
  useEffect(() => {
    if (!isAdmin) return
    const update = () => {void fetchUsers().then(setManagedUsers).catch(() => undefined)}
    window.addEventListener('profile.changed',update)
    return () => window.removeEventListener('profile.changed',update)
  },[isAdmin])
  const tabs = [ ['general','Tài khoản & thành viên'], ['inventory','Nhà & thiết bị'], ['speech','Trợ lý & giọng nói'], ['system','Hệ thống'], ['activity','Lịch sử hoạt động'], ...(isAdmin ? [['mock','Dữ liệu mô phỏng']] : []) ]
  return <TabletScreen>
    <nav aria-label="Cài đặt" className="mb-3 flex shrink-0 flex-wrap gap-1 rounded-xl border bg-white p-2">
      {tabs.map(([key,label]) => <button key={key} onClick={() => setSearchParams({tab:key})} className={`rounded-lg px-3 py-2 text-xs font-semibold ${activeTab === key ? 'bg-[#1E4D38] text-white' : 'text-[#5A6860]'}`}>{label}</button>)}
    </nav>
    <div className="min-h-0 flex-1 overflow-y-auto space-y-4">
      {activeTab === 'inventory' ? <InventoryPanel /> : activeTab === 'system' ? <><SystemPanel /><HomesPanel /></> : activeTab === 'activity' ? <ActivityPanel /> : activeTab === 'speech' || activeTab === 'hitl' ? <><LLMSettingsPanel /><SpeechSettingsPanel /><HitlSettingsPanel /></> : activeTab === 'mock' && isAdmin ? <MockPanel /> : <>
        <ProfilePanel />
          <div className="shrink-0 rounded-2xl border border-[#E6ECE3] bg-white p-3 shadow-sm">
            <h3 className="font-display text-xs font-bold text-[#1C2721]">
              Thành viên ngôi nhà
            </h3>
            <div className="mt-2 space-y-1.5 text-[10px]">
              {homeLoading && (
                <p className="rounded-xl bg-[#F8FAF7] p-2 text-[#718076]">
                  Đang tải thành viên...
                </p>
              )}
              {!homeLoading && homeError && (
                <p className="rounded-xl bg-red-50 p-2 text-red-700">
                  Không tải được danh sách thành viên.
                </p>
              )}
              {!homeLoading && !homeError && members.length === 0 && (
                <p className="rounded-xl bg-[#F8FAF7] p-2 text-[#718076]">
                  Chưa có thành viên.
                </p>
              )}
              {displayedMembers.map((member) => (
                <div
                  key={member.id}
                  className="flex items-center justify-between rounded-xl bg-[#F8FAF7] p-2"
                >
                  <div className="flex items-center gap-2">
                    <span className="flex h-7 w-7 items-center justify-center rounded-full bg-[#E2EFE5]">
                      <span className="text-[10px] font-bold text-[#1E4D38]">
                        {member.initial || member.name.charAt(0).toUpperCase()}
                      </span>
                    </span>
                    <div>
                      <p className="font-bold text-[#1C2721]">{member.name}</p>
                      <p className="text-[9px] text-[#718076]">
                        {member.role === 'admin' ? 'Quản trị viên' : 'Thành viên'}
                      </p>
                    </div>
                  </div>
                  {isAdmin && 'email' in member ? (
                    <div className="flex items-center gap-1">
                      <button type="button" onClick={() => openEditUser(member as UserProfile)} className="rounded-md border border-[#D5E5D8] bg-white px-1.5 py-0.5 text-[9px] font-bold text-[#1E4D38] hover:bg-[#EAF5ED]">Sửa</button>
                      {member.id !== session?.memberId && (
                        <button type="button" onClick={() => void removeUser(member as UserProfile)} className="rounded-md border border-red-200 bg-white px-1.5 py-0.5 text-[9px] font-bold text-red-600 hover:bg-red-50">Xóa</button>
                      )}
                    </div>
                  ) : null}
                </div>
              ))}
              {isAdmin && (
                <>
                  {showUserForm && (
                    <div className="grid grid-cols-2 gap-1.5 rounded-xl border border-[#D5E5D8] bg-white p-2">
                      <input value={userForm.name} onChange={(e) => setUserForm((f) => ({ ...f, name: e.target.value }))} placeholder="Tên thành viên" className="rounded-md border border-[#E0E7DE] px-2 py-1 outline-none" />
                      <select value={userForm.role} onChange={(e) => setUserForm((f) => ({ ...f, role: e.target.value as 'admin' | 'member' }))} disabled={editingUser?.id === session?.memberId} className="rounded-md border border-[#E0E7DE] px-2 py-1 outline-none disabled:opacity-60">
                        <option value="member">Thành viên</option>
                        <option value="admin">Quản trị viên</option>
                      </select>
                      <input type="email" value={userForm.email} onChange={(e) => setUserForm((f) => ({ ...f, email: e.target.value }))} placeholder="Email" className="rounded-md border border-[#E0E7DE] px-2 py-1 outline-none" />
                      <input value={userForm.phone} onChange={(e) => setUserForm((f) => ({ ...f, phone: e.target.value }))} placeholder="Số điện thoại" className="rounded-md border border-[#E0E7DE] px-2 py-1 outline-none" />
                      <div className="col-span-2"><PinField label={editingUser ? 'PIN mới (để trống nếu giữ)' : 'PIN thành viên (4 chữ số)'} value={userForm.pin} onChange={pin => setUserForm(f => ({...f,pin}))} required={!editingUser} /></div>
                      <div className="col-span-2 flex justify-end gap-1">
                        <button type="button" onClick={() => setShowUserForm(false)} className="rounded-md px-2 py-1 font-semibold text-[#718076]">Hủy</button>
                        <button type="button" disabled={!userForm.name.trim()} onClick={() => void saveUser()} className="rounded-md bg-[#1E4D38] px-2 py-1 font-bold text-white disabled:opacity-50">Lưu</button>
                      </div>
                    </div>
                  )}
                  {!showUserForm && (
                    <button
                      type="button"
                      onClick={openCreateUser}
                      className="flex w-full items-center justify-center gap-1 rounded-xl border border-dashed border-[#2D6A4F] py-2 text-[10px] font-bold text-[#1E4D38] hover:bg-[#EAF5ED]"
                    >
                      <span>+</span>
                      <span>Thêm thành viên</span>
                    </button>
                  )}
                </>
              )}
            </div>
          </div>

      </>}
    </div>
  </TabletScreen>
}
