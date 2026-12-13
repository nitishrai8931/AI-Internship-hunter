import "./style.css";
export const metadata = { title: "System status | AI Internship Hunter" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
