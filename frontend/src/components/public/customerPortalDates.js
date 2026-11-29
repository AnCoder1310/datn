export const dateInput = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'short' });
export const clock = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit' });
const dateTime = new Intl.DateTimeFormat('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', dateStyle: 'medium', timeStyle: 'short' });
export const appointmentName = (kind) => kind === 'test_drive' ? 'Lái thử' : 'Tư vấn';
export const formatAppointment = (value) => value ? dateTime.format(new Date(value)) : 'Chờ thống nhất thời gian';

