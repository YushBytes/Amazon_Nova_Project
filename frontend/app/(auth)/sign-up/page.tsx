import type { Metadata } from "next";
import { Suspense } from "react";
import { SignUpForm } from "@/features/auth/auth-forms";

export const metadata: Metadata = { title: "Create an account" };

export default function SignUpPage() {
  return (
    <Suspense>
      <SignUpForm />
    </Suspense>
  );
}
