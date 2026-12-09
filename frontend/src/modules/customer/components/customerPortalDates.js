export const dateInput = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'short' });
export const clock = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit' });
const dateTime = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'medium', timeStyle: 'short' });
export const appointmentName = (kind) => kind === 'test_drive' ? 'Lái thử' : 'Tư vấn';
export const formatAppointment = (value) => value ? dateTime.format(new Date(value)) : 'Chờ thống nhất thời gian';


const dayKey = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh' });
const dayName = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', weekday: 'long', day: '2-digit', month: '2-digit', year: 'numeric' });
/** Day separator for chat threads: "Hôm nay", "Hôm qua" or the full date, in Vietnam time. */
export function dayLabel(value, now = new Date()) {
  const date = new Date(value);
  const key = dayKey.format(date);
  if (key === dayKey.format(now)) return 'Hôm nay';
  if (key === dayKey.format(new Date(now.getTime() - 86_400_000))) return 'Hôm qua';
  return dayName.format(date);
}
