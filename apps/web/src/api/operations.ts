export type Activity = {id:string;subject:string;kind:string;status:string;source:string;actor_name:string|null;created_at:string;is_read:boolean;details:{error?:string;desired_state?:Record<string,unknown>;reported_state?:Record<string,unknown>}}
export const sourceLabel:Record<string,string> = {interface:'Giao diện',agent:'Trợ lý',schedule:'Lịch tự động',system:'Hệ thống'}
const keys:Record<string,string> = {power:'Nguồn',brightness:'Độ sáng',temperature:'Nhiệt độ',mode:'Chế độ',speed:'Tốc độ',volume:'Âm lượng',position:'Vị trí',recording:'Ghi hình',locked:'Khóa cửa'}
const errors:Record<string,string> = {device_offline:'Thiết bị mất kết nối',mqtt_timeout:'Thiết bị chưa phản hồi',mqtt_unavailable:'Kết nối MQTT chưa sẵn sàng',mqtt_disconnected:'Kết nối MQTT bị gián đoạn',unsupported_transport:'Kết nối thiết bị chưa được hỗ trợ',state_not_acknowledged:'Thiết bị chưa xác nhận trạng thái yêu cầu',transport_failed:'Gửi lệnh đến thiết bị thất bại'}
export function activityText(item:Activity) {
  if (item.kind === 'device.offline') return 'Thiết bị mất kết nối'
  if (item.kind === 'schedule.run') return item.status === 'success' ? 'Lịch đã chạy thành công' : 'Lịch chạy thất bại'
  const state = item.details.reported_state || item.details.desired_state
  const values = Object.entries(state || {}).map(([key,value]) => `${keys[key] || key}: ${typeof value === 'boolean' ? value ? 'Bật' : 'Tắt' : value}`).join(' · ')
  const reason = item.details.error ? errors[item.details.error] || 'Không xác nhận được kết quả. Kiểm tra kết nối thiết bị.' : ''
  return `${item.status === 'succeeded' ? 'Đã thực hiện' : 'Thực hiện thất bại'}${values ? ` · ${values}` : ''}${reason ? ` · ${reason}` : ''}`
}
