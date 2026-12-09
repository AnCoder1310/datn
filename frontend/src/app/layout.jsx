import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/be-vietnam-pro/500.css';
import '@fontsource/be-vietnam-pro/600.css';
import '@fontsource/be-vietnam-pro/700.css';
import '../styles/colors.css';
import '../styles/globals.css';
import '../styles/workspace.css';
import '../styles/design-system.css';
import '../modules/admin/components/managerShowrooms.css';
import { SessionProvider } from '../shared/session/SessionProvider';

export const metadata = {
  title: 'VinFast AI Sales Coach | Nền tảng Đào tạo Bán hàng VinFast',
  description: 'Nền tảng đào tạo kỹ năng tư vấn bán hàng ô tô điện VinFast tích hợp AI Sales Coach và Copilot',
  icons: { icon: '/favicon.svg' },
};

export default function RootLayout({ children }) {
  return (
    <html lang="vi">
      {/* Browser extensions can add attributes to the body before hydration. */}
      <body suppressHydrationWarning><SessionProvider>{children}</SessionProvider></body>
    </html>
  );
}
