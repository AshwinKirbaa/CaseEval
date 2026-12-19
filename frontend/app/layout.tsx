import type { Metadata } from "next";
import "./globals.css";
export const metadata: Metadata = { title: "DSIA — Solution Intelligence", description: "Local dataset intelligence workbench" };
export default function Layout({children}:{children:React.ReactNode}) {
  return <html lang="en"><body>{children}</body></html>;
}
