import type { Metadata } from "next";
import { AccountSettings } from "@/features/account/account-settings";

export const metadata: Metadata = { title: "Account settings" };

export default function AccountPage() {
  return <AccountSettings />;
}
