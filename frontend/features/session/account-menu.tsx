"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ChevronDown, UserRound } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useToast } from "@/components/ui/toast";
import { describeError } from "@/lib/api/client";
import { signInHref } from "@/lib/navigation/safe-next";
import { useSession, useSignOut } from "./session";

/** Header control: the account menu when signed in, otherwise "Sign in". */
export function AccountMenu() {
  const state = useSession();
  const signOut = useSignOut();
  const router = useRouter();
  const pathname = usePathname();
  const toast = useToast();

  if (state.status !== "signed-in") {
    if (state.status === "loading") return null;
    return (
      <Button asChild variant="secondary" size="sm">
        <Link href="/sign-in">Sign in</Link>
      </Button>
    );
  }
  const { user } = state.session;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="sm" aria-label={`Account: ${user.display_name}`}>
          {/* Below sm the header has room for an icon only (320 px reflow). */}
          <UserRound aria-hidden="true" className="size-4 sm:hidden" strokeWidth={1.5} />
          <span className="hidden max-w-40 truncate sm:inline">{user.display_name}</span>
          <ChevronDown aria-hidden="true" className="size-4" strokeWidth={1.5} />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent>
        <div className="border-rule mb-1 border-b px-3 pt-1 pb-2">
          <p className="type-label truncate">{user.display_name}</p>
          {user.email ? <p className="type-small text-muted truncate">{user.email}</p> : null}
        </div>
        <DropdownMenuItem onSelect={() => router.push("/account")}>
          Account settings
        </DropdownMenuItem>
        <DropdownMenuItem
          disabled={signOut.isPending}
          onSelect={() =>
            signOut.mutate(undefined, {
              onSuccess: () => router.replace(signInHref(pathname, "signed-out")),
              onError: (error) =>
                toast({
                  tone: "danger",
                  title: "You are still signed in",
                  description: describeError(error, "Signing out failed. Try again."),
                }),
            })
          }
        >
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
